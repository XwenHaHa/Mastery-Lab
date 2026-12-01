"""Deterministic extraction for the supported Mermaid flowchart subset."""
from __future__ import annotations
import hashlib
import re
from typing import Any

PARSER_VERSION = "mermaid-flowchart-v1"
SCHEMA_VERSION = 1
_HEADER = re.compile(r"^(?:flowchart|graph)\s+(TB|TD|BT|RL|LR)\s*$", re.I)
_EDGE = re.compile(r"^(.+?)\s+(<-->|<---|---|-->|-\.->|==>|--o|--x)\s*(?:\|([^|]*)\|\s*)?(.+?)\s*$")
_NODE = re.compile(r"^([A-Za-z0-9_][A-Za-z0-9_.:-]*)(?:\(\((.*?)\)\)|\((.*?)\)|\{(.*?)\}|\[\[(.*?)\]\]|\[(.*?)\]|>(.*?)\])?$")


def _node(token: str) -> tuple[str, str, str]:
    match = _NODE.fullmatch(token.strip())
    if not match:
        raise ValueError("unsupported_node_syntax")
    node_id = match.group(1)
    values = match.groups()[1:]
    index = next((i for i, value in enumerate(values) if value is not None), None)
    if index is None:
        return node_id, node_id, "rectangle"
    return node_id, values[index], ("stadium", "rounded", "diamond", "subroutine", "rectangle", "asymmetric")[index]


def validate_diagram(diagram: dict[str, Any]) -> dict[str, Any]:
    issues: list[dict[str, str]] = []
    nodes = diagram.get("nodes") or []
    edges = diagram.get("edges") or []
    ids = [node.get("id") for node in nodes]
    known = set(ids)
    if len(ids) != len(known):
        issues.append({"code": "duplicate_node_id", "message": "Node IDs must be unique."})
    for edge in edges:
        if edge.get("source") not in known:
            issues.append({"code": "edge_source_missing", "message": f"Unknown edge source: {edge.get('source')}"})
        if edge.get("target") not in known:
            issues.append({"code": "edge_target_missing", "message": f"Unknown edge target: {edge.get('target')}"})
    if diagram.get("diagram_type") == "flowchart":
        kinds = {node.get("node_type") for node in nodes}
        if "start" not in kinds:
            issues.append({"code": "flow_without_start", "message": "Flowchart has no start node."})
        if "end" not in kinds:
            issues.append({"code": "flow_without_end", "message": "Flowchart has no end node."})
    return {"valid": not issues, "issues": issues}


class DiagramRecognizer:
    def recognize(self, source: str, *, source_type: str = "unknown", source_location: dict[str, Any] | None = None) -> dict[str, Any]:
        lines = [line.strip() for line in source.strip("\ufeff\n\r ").splitlines() if line.strip() and not line.strip().startswith("%%")]
        header = _HEADER.fullmatch(lines[0]) if lines else None
        diagram_type = "flowchart" if lines and lines[0].lower().startswith("flowchart ") else "graph"
        if lines and lines[0].lower().startswith("statediagram"):
            diagram_type = "state_diagram"
        result: dict[str, Any] = {
            "diagram_type": diagram_type, "source_type": source_type, "source_content": source,
            "source_location": source_location or {}, "recognition_method": "deterministic_mermaid",
            "confidence": 1.0, "schema_version": SCHEMA_VERSION, "parser_version": PARSER_VERSION,
            "content_hash": hashlib.sha256(source.encode("utf-8")).hexdigest(), "nodes": [], "edges": [],
            "parse_status": "unsupported", "issues": [],
        }
        if not header:
            return result
        direction = header.group(1).upper()
        result["layout_direction"] = "TB" if direction == "TD" else direction
        nodes: dict[str, dict[str, Any]] = {}
        edges: list[dict[str, str]] = []
        unsupported = False

        def add_node(token: str) -> str:
            node_id, label, shape = _node(token)
            if node_id not in nodes:
                nodes[node_id] = {"id": node_id, "label": label, "shape": shape,
                                  "node_type": "decision" if shape == "diamond" else "process"}
                if shape == "stadium" and not nodes.keys() - {node_id}:
                    nodes[node_id]["node_type"] = "start"
            elif label != node_id:
                nodes[node_id].update(label=label, shape=shape)
            return node_id

        try:
            for line in lines[1:]:
                if line.startswith(("subgraph ", "classDef ", "style ")) or line == "end" or line.startswith("direction "):
                    unsupported = True
                    continue
                match = _EDGE.search(line)
                if not match:
                    add_node(line)
                    continue
                left, arrow, label, right = match.groups()
                left_id, right_id = add_node(left), add_node(right)
                if arrow == "<---":
                    source_id, target_id = right_id, left_id
                else:
                    source_id, target_id = left_id, right_id
                edge_type = "bidirectional" if arrow == "<-->" else "directed" if ">" in arrow or arrow == "<---" else "undirected"
                edges.append({"source": source_id, "target": target_id, "label": (label or "").strip(),
                              "edge_type": edge_type, "direction": arrow.strip()})
        except ValueError:
            unsupported = True
        if unsupported:
            return result
        incoming = {edge["target"] for edge in edges}
        outgoing = {edge["source"] for edge in edges}
        for node in nodes.values():
            if node["node_type"] == "start" and node["id"] in incoming:
                node["node_type"] = "process"
            if node["id"] in incoming and node["id"] not in outgoing and node["shape"] == "stadium":
                node["node_type"] = "end"
        result.update(nodes=list(nodes.values()), edges=edges, parse_status="parsed")
        result["issues"] = validate_diagram(result)["issues"]
        return result
