"""Versioned adapters from parser-specific snapshots to the canonical material tree."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .md_parser import ParsedMaterial

UNIFIED_SCHEMA_VERSION = 1
KNOWN_NODE_TYPES = {
    "document", "chapter", "section", "heading", "paragraph", "list", "list_item",
    "table", "table_row", "table_cell", "code", "image", "formula", "flowchart",
    "quote", "page", "slide", "link", "audio", "video", "unknown",
}
TYPE_ALIASES = {"code_block": "code", "text": "paragraph"}
LOCATION_FIELDS = (
    "page_number", "slide_number", "paragraph_index", "block_index", "table_index",
    "row_index", "column_index", "bounding_box", "heading_path", "anchor",
)
FENCE_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})[ \t]*(.*)$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stable_id(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:32]


def _json_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _node_type(raw_type: str) -> str:
    normalized = TYPE_ALIASES.get(raw_type, raw_type)
    return normalized if normalized in KNOWN_NODE_TYPES else "unknown"


def normalize_location(location: dict[str, Any] | None, *, source_type: str, source_uri: str,
                       heading_path: list[str] | None = None) -> dict[str, Any]:
    """Return typed common locator keys without discarding format-specific fields."""
    raw = dict(location or {})
    normalized: dict[str, Any] = {
        "source_type": source_type,
        "source_uri": raw.get("url") or source_uri,
    }
    for key in LOCATION_FIELDS:
        normalized[key] = raw.get(key)
    if heading_path and not normalized["heading_path"]:
        normalized["heading_path"] = list(heading_path)
    known = {"url", *LOCATION_FIELDS, "part", "quality", "page_type", "confidence", "locator_metadata"}
    normalized["locator_metadata"] = {**dict(raw.get("locator_metadata") or {}), **{key: value for key, value in raw.items() if key not in known}}
    if "part" in raw:
        normalized["part"] = raw["part"]
    return normalized


@dataclass
class UnifiedMaterialNode:
    node_key: str
    parent_key: str | None
    node_type: str
    order_index: int
    text_content: str
    structured_content: dict[str, Any] = field(default_factory=dict)
    asset_id: int | None = None
    source_location: dict[str, Any] = field(default_factory=dict)
    parse_quality: str | float | None = None
    parse_status: str = "parsed"
    metadata: dict[str, Any] = field(default_factory=dict)
    knowledge_point_ids: list[int] = field(default_factory=list)


@dataclass
class UnifiedMaterialDocument:
    document_key: str
    schema_version: int
    parser_version: str
    source_type: str
    title: str
    source_name: str
    source_uri: str
    content_version: str
    imported_at: str
    parsed_at: str
    parse_status: str
    parse_summary: dict[str, Any]
    language: str | None
    metadata: dict[str, Any]
    nodes: list[UnifiedMaterialNode]
    source_snapshot: dict[str, Any] | None = None


def _text_from_content(content: dict[str, Any]) -> str:
    text = content.get("text") or content.get("title") or ""
    if text:
        return str(text)
    if content.get("text_blocks"):
        return "\n".join(str(item.get("text", "")) for item in content["text_blocks"] if item.get("text"))
    if content.get("speaker_notes"):
        return str(content["speaker_notes"])
    return ""


def _parse_quality(location: dict[str, Any], metadata: dict[str, Any]) -> str | float | None:
    quality = location.get("quality", metadata.get("parse_quality", metadata.get("confidence")))
    if isinstance(quality, (int, float)) and not isinstance(quality, bool):
        return max(0.0, min(1.0, float(quality)))
    if isinstance(quality, str):
        return quality
    return None


def _flatten_source_blocks(source: dict[str, Any], source_uri: str) -> list[UnifiedMaterialNode]:
    source_type = str(source.get("source_type", "unknown"))
    point_sources = source.get("point_sources", {})
    block_points: dict[str, list[int]] = {}
    for point_id, block_ids in point_sources.items():
        try:
            numeric_point_id = int(point_id)
        except (TypeError, ValueError):
            continue
        for block_id in block_ids:
            block_points.setdefault(str(block_id), []).append(numeric_point_id)
    nodes: list[UnifiedMaterialNode] = []
    order = 0

    def visit(blocks: list[dict[str, Any]], inherited_parent: str | None = None,
              inherited_heading: list[str] | None = None) -> None:
        nonlocal order
        for block in blocks:
            raw_type = str(block.get("content_type", "unknown"))
            content = dict(block.get("content") or {})
            block_id = str(block.get("id") or _stable_id(source_type, str(order), raw_type))
            raw_hierarchy = block.get("hierarchy", [])
            hierarchy = [
                str(item.get("title", "")) if isinstance(item, dict) else str(item)
                for item in raw_hierarchy
                if (item.get("title") if isinstance(item, dict) else item)
            ]
            hierarchy_ids = [str(item.get("id")) for item in raw_hierarchy if isinstance(item, dict) and item.get("id")]
            parent_key = inherited_parent
            if raw_type == "heading":
                parent_key = hierarchy_ids[-2] if len(hierarchy_ids) > 1 else inherited_parent
            elif hierarchy_ids:
                parent_key = hierarchy_ids[-1]
            location = dict(block.get("source_location") or {})
            metadata = dict(block.get("metadata") or {})
            original_type = raw_type
            normalized_type = _node_type(raw_type)
            if normalized_type == "unknown":
                metadata.setdefault("original_type", original_type)
                metadata.setdefault("raw_metadata", dict(block.get("metadata") or {}))
            asset_ids = [int(value) for value in block.get("material_refs", []) if isinstance(value, int)]
            for run in content.get("runs", []):
                if isinstance(run.get("material_id"), int):
                    asset_ids.append(run["material_id"])
            quality = _parse_quality(location, metadata)
            if normalized_type == "unknown":
                parse_status = "unrecognized"
            elif quality in {"failed", "ocr_pending"}:
                parse_status = "unparsed"
            elif quality in {"low_confidence", "uncertain", "structure_uncertain", "partial"}:
                parse_status = "needs_review"
            else:
                parse_status = "parsed"
            node = UnifiedMaterialNode(
                node_key=block_id,
                parent_key=parent_key,
                node_type=normalized_type,
                order_index=int(block.get("order_index", order)),
                text_content=_text_from_content(content),
                structured_content=content,
                asset_id=asset_ids[0] if asset_ids else None,
                source_location=normalize_location(location, source_type=source_type, source_uri=source_uri, heading_path=hierarchy),
                parse_quality=quality,
                parse_status=parse_status,
                metadata={**metadata, "original_type": original_type} if normalized_type == "unknown" else metadata,
                knowledge_point_ids=block_points.get(block_id, []),
            )
            if len(asset_ids) > 1:
                node.metadata["asset_ids"] = list(dict.fromkeys(asset_ids))
            nodes.append(node)
            order += 1
            if raw_type == "table":
                for cell in content.get("cells", []):
                    row = int(cell.get("row", 0))
                    column = int(cell.get("column", 0))
                    cell_key = f"{block_id}:r{row}:c{column}"
                    cell_content = {key: cell[key] for key in ("row", "column", "row_span", "col_span") if key in cell}
                    nodes.append(UnifiedMaterialNode(
                        node_key=cell_key,
                        parent_key=block_id,
                        node_type="table_cell",
                        order_index=order,
                        text_content="\n".join(_text_from_content(item.get("content") or {}) for item in cell.get("blocks", [])),
                        structured_content=cell_content,
                        source_location=normalize_location({**location, "row_index": row, "column_index": column}, source_type=source_type, source_uri=source_uri, heading_path=hierarchy),
                        parse_quality=node.parse_quality,
                        metadata={"row_span": cell.get("row_span", 1), "col_span": cell.get("col_span", 1)},
                        knowledge_point_ids=node.knowledge_point_ids.copy(),
                    ))
                    order += 1
                    visit(cell.get("blocks", []), cell_key, hierarchy)

    visit(list(source.get("blocks", [])))
    return nodes


def adapt_source_document(source: dict[str, Any], *, source_uri: str, title: str,
                          source_name: str | None = None, content_version: str | None = None,
                          imported_at: str | None = None, parsed_at: str | None = None) -> UnifiedMaterialDocument:
    source_type = str(source.get("source_type", "unknown"))
    source_name = source_name or str(source.get("source_name") or title)
    content_version = content_version or str(source.get("source_sha256") or _json_hash(source))
    document_key = _stable_id(str(source.get("document_id", "")), content_version)
    metadata = {key: source[key] for key in ("original_url", "final_url", "fetched_at", "http_status", "encoding", "description", "language", "pages", "projection_structure") if key in source}
    summary = {
        "warnings": list(source.get("warnings", [])),
        "node_count": len(source.get("blocks", [])),
        "unrecognized_count": sum(1 for node in _flatten_source_blocks(source, source_uri) if node.node_type == "unknown"),
    }
    nodes = _flatten_source_blocks(source, source_uri)
    return UnifiedMaterialDocument(
        document_key=document_key,
        schema_version=UNIFIED_SCHEMA_VERSION,
        parser_version=str(source.get("parser_version", "unknown")),
        source_type=source_type,
        title=title,
        source_name=source_name,
        source_uri=source_uri,
        content_version=content_version,
        imported_at=imported_at or _now(),
        parsed_at=parsed_at or _now(),
        parse_status="needs_review" if summary["warnings"] or summary["unrecognized_count"] else "parsed",
        parse_summary=summary,
        language=source.get("language"),
        metadata=metadata,
        nodes=nodes,
        source_snapshot=source,
    )


def _markdown_nodes(parsed: ParsedMaterial, *, source_uri: str, content_version: str) -> list[UnifiedMaterialNode]:
    nodes: list[UnifiedMaterialNode] = []
    order = 0
    document_key = _stable_id("markdown", content_version)

    def add(node_key: str, parent_key: str | None, node_type: str, text: str, structured: dict[str, Any],
            heading_path: list[str], metadata: dict[str, Any] | None = None) -> None:
        nonlocal order
        nodes.append(UnifiedMaterialNode(
            node_key=node_key, parent_key=parent_key, node_type=node_type, order_index=order,
            text_content=text, structured_content=structured,
            source_location=normalize_location({"heading_path": heading_path, "locator_metadata": {"position": "not-available"}}, source_type="markdown", source_uri=source_uri, heading_path=heading_path),
            metadata=metadata or {},
        ))
        order += 1

    add(f"{document_key}:document", None, "document", parsed.title, {"description": parsed.description}, [])
    for chapter_index, chapter in enumerate(parsed.chapters):
        chapter_key = f"{document_key}:chapter:{chapter_index}"
        add(chapter_key, f"{document_key}:document", "chapter", chapter.title, {"description": chapter.description}, [chapter.title])
        for point_index, point in enumerate(chapter.points):
            section_key = f"{document_key}:section:{chapter_index}:{point_index}"
            heading_path = [chapter.title, point.title]
            add(section_key, chapter_key, "section", point.title, {"level": point.level, "content": list(point.content)}, heading_path, {"chapter_index": chapter_index, "knowledge_point_index": point_index})
            inside_code = False
            marker = ""
            language = "text"
            buffer: list[str] = []
            paragraphs: list[str] = []
            child_index = 0
            def flush_paragraph() -> None:
                nonlocal child_index
                text = "\n".join(paragraphs).strip()
                if text:
                    add(f"{section_key}:paragraph:{child_index}", section_key, "paragraph", text, {"markdown_lines": paragraphs.copy()}, heading_path)
                    child_index += 1
                paragraphs.clear()
            for line in point.content:
                match = FENCE_RE.match(line)
                if match:
                    if not inside_code:
                        flush_paragraph()
                        inside_code = True
                        marker = match.group(1)[0]
                        language = (match.group(2).strip().split(" ")[0] if match.group(2).strip() else "text")
                        buffer = []
                    elif match.group(1)[0] == marker:
                        code = "\n".join(buffer)
                        add(f"{section_key}:code:{child_index}", section_key, "code", code, {"text": code}, heading_path, {"language": language})
                        child_index += 1
                        inside_code = False
                        buffer = []
                    else:
                        buffer.append(line)
                elif inside_code:
                    buffer.append(line)
                elif not line.strip():
                    flush_paragraph()
                else:
                    paragraphs.append(line)
            if inside_code:
                add(f"{section_key}:code:{child_index}", section_key, "code", "\n".join(buffer), {"text": "\n".join(buffer)}, heading_path, {"language": language, "unclosed_fence": True})
            else:
                flush_paragraph()
    return nodes


def adapt_parsed_material(parsed: ParsedMaterial, *, source_type: str, source_name: str,
                          source_uri: str, content_version: str, imported_at: str | None = None,
                          parsed_at: str | None = None) -> UnifiedMaterialDocument:
    if parsed.source_document:
        return adapt_source_document(parsed.source_document, source_uri=source_uri, title=parsed.title,
                                     source_name=source_name, content_version=content_version,
                                     imported_at=imported_at, parsed_at=parsed_at)
    nodes = _markdown_nodes(parsed, source_uri=source_uri, content_version=content_version)
    key = _stable_id("markdown", content_version)
    return UnifiedMaterialDocument(
        document_key=key, schema_version=UNIFIED_SCHEMA_VERSION, parser_version="markdown-adapter-v1",
        source_type=source_type, title=parsed.title, source_name=source_name, source_uri=source_uri,
        content_version=content_version, imported_at=imported_at or _now(), parsed_at=parsed_at or _now(),
        parse_status="needs_review" if parsed.warnings else "parsed",
        parse_summary={**parsed.stats, "warnings": list(parsed.warnings), "node_count": len(nodes)},
        language=None, metadata={"adapter": "markdown-adapter-v1"}, nodes=nodes, source_snapshot=None,
    )



def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _datetime(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.now(timezone.utc)


def _save_document(session, course, unified: UnifiedMaterialDocument) -> Any:
    from ..db.models import DiagramRecord, FormulaContentRecord, MaterialDocument, MaterialNode, MaterialNodePoint
    from .formula_recognition import FormulaRecognizer, normalize_formula

    recognizer = FormulaRecognizer()

    document_key = _stable_id(unified.document_key, str(course.id))
    document = MaterialDocument(
        owner_id=course.owner_id,
        course_id=course.id,
        document_key=document_key,
        schema_version=unified.schema_version,
        parser_version=unified.parser_version,
        source_type=unified.source_type,
        title=unified.title,
        source_name=unified.source_name,
        source_uri=unified.source_uri,
        content_version=unified.content_version,
        imported_at=_datetime(unified.imported_at),
        parsed_at=_datetime(unified.parsed_at),
        parse_status=unified.parse_status,
        parse_summary_json=_dump(unified.parse_summary),
        language=unified.language,
        metadata_json=_dump(unified.metadata),
        source_snapshot_json=_dump(unified.source_snapshot or {}),
    )
    session.add(document)
    session.flush()
    node_ids: dict[str, int] = {}
    point_ids = {point.id for chapter in course.chapters for point in chapter.knowledge_points}
    for source_node in unified.nodes:
        parent_id = node_ids.get(source_node.parent_key) if source_node.parent_key else None
        valid_points = [point_id for point_id in source_node.knowledge_point_ids if point_id in point_ids]
        chapter_index = source_node.metadata.get("chapter_index")
        point_index = source_node.metadata.get("knowledge_point_index")
        if not valid_points and isinstance(chapter_index, int) and isinstance(point_index, int):
            try:
                valid_points = [course.chapters[chapter_index].knowledge_points[point_index].id]
            except IndexError:
                valid_points = []
        primary_point = valid_points[0] if valid_points else None
        node = MaterialNode(
            owner_id=document.owner_id,
            document_id=document.id,
            node_key=source_node.node_key[:128],
            parent_node_id=parent_id,
            knowledge_point_id=primary_point,
            node_type=source_node.node_type,
            order_index=source_node.order_index,
            text_content=source_node.text_content,
            structured_content_json=_dump(source_node.structured_content),
            asset_id=source_node.asset_id,
            source_location_json=_dump(source_node.source_location),
            parse_quality=None if source_node.parse_quality is None else str(source_node.parse_quality)[:32],
            parse_status=source_node.parse_status,
            metadata_json=_dump(source_node.metadata),
        )
        session.add(node)
        session.flush()
        node_ids[source_node.node_key] = node.id
        if source_node.node_type == "code" and str(source_node.metadata.get("language", "")).lower() == "mermaid":
            from .diagram_recognition import DiagramRecognizer

            diagram = DiagramRecognizer().recognize(
                source_node.text_content, source_type=unified.source_type,
                source_location=source_node.source_location,
            )
            session.add(DiagramRecord(
                owner_id=document.owner_id,
                course_id=course.id, document_id=document.id, node_id=node.id,
                source_asset_id=source_node.asset_id, diagram_type=diagram["diagram_type"],
                source_type=unified.source_type, title=source_node.source_location.get("heading_path", [""])[-1] if source_node.source_location.get("heading_path") else "",
                content_hash=diagram["content_hash"], schema_version=diagram["schema_version"],
                parser_version=diagram["parser_version"], parse_status=diagram["parse_status"],
                diagram_json=_dump(diagram),
            ))
        formula_source = source_node.text_content or _dump(source_node.structured_content)
        formulas = [] if source_node.node_type == "code" else recognizer.recognize(
            formula_source,
            source_type=unified.source_type,
            source_location=source_node.source_location,
        )
        if source_node.node_type == "formula" and not formulas:
            raw_formula = source_node.structured_content.get("latex") or source_node.structured_content.get("mathml") or source_node.text_content
            if raw_formula:
                formulas = [normalize_formula(
                    str(raw_formula), unified.source_type, source_location=source_node.source_location
                )]
        for formula in formulas:
            session.add(FormulaContentRecord(
                owner_id=document.owner_id,
                document_id=document.id,
                node_id=node.id,
                source_asset_id=source_node.asset_id,
                source_type=formula.source_type,
                original_content=formula.original_content,
                latex=formula.latex,
                mathml=formula.mathml,
                plain_text=formula.plain_text,
                formula_type=formula.formula_type,
                variables_json=_dump(formula.variables),
                symbols_json=_dump(formula.symbols),
                semantic_structure_json=_dump(formula.semantic_structure),
                confidence=formula.confidence,
                recognition_method=formula.recognition_method,
                source_location_json=_dump(formula.source_location),
                parse_status=formula.parse_status,
                content_hash=formula.content_hash,
                parser_version=formula.parser_version,
            ))
        for point_id in valid_points:
            session.add(MaterialNodePoint(owner_id=document.owner_id, node_id=node.id, knowledge_point_id=point_id))
    session.flush()
    return document


def _attach_point_links(unified: UnifiedMaterialDocument, course) -> None:
    sections = [node for node in unified.nodes if node.node_type == "section" and "knowledge_point_index" in node.metadata]
    for section in sections:
        chapter_index = section.metadata.get("chapter_index", 0)
        point_index = section.metadata.get("knowledge_point_index", 0)
        try:
            point = course.chapters[chapter_index].knowledge_points[point_index]
        except (IndexError, TypeError):
            continue
        if point.id not in section.knowledge_point_ids:
            section.knowledge_point_ids.append(point.id)
        descendants = {section.node_key}
        for candidate in unified.nodes:
            if candidate is section:
                continue
            parent_key = candidate.parent_key
            if parent_key in descendants:
                descendants.add(candidate.node_key)
                if point.id not in candidate.knowledge_point_ids:
                    candidate.knowledge_point_ids.append(point.id)


def persist_unified_document(session, course, parsed: ParsedMaterial, *, source_name: str,
                             source_uri: str, content_version: str) -> Any:
    """Persist canonical nodes alongside the immutable source snapshot in caller's transaction."""
    raw_meta = json.loads(course.parse_meta or "{}")
    source = raw_meta.get("source_document")
    if isinstance(source, dict):
        unified = adapt_source_document(
            source, source_uri=source_uri, title=parsed.title, source_name=source_name,
            content_version=content_version, imported_at=course.created_at.isoformat() if course.created_at else None,
        )
    else:
        unified = adapt_parsed_material(
            parsed, source_type=course.source_type, source_name=source_name, source_uri=source_uri,
            content_version=content_version, imported_at=course.created_at.isoformat() if course.created_at else None,
        )
    if not unified.source_snapshot:
        _attach_point_links(unified, course)
    return _save_document(session, course, unified)


def ensure_diagram_records(session) -> int:
    """Idempotently recognize Mermaid nodes already stored in canonical documents."""
    from ..db.models import DiagramRecord, MaterialDocument, MaterialNode
    from .diagram_recognition import DiagramRecognizer

    existing = {(node_id, content_hash, parser_version) for node_id, content_hash, parser_version in
                session.query(DiagramRecord.node_id, DiagramRecord.content_hash, DiagramRecord.parser_version).all()}
    rows = session.query(MaterialNode, MaterialDocument).join(
        MaterialDocument, MaterialNode.document_id == MaterialDocument.id
    ).filter(MaterialNode.node_type == "code").order_by(MaterialNode.id).all()
    recognizer = DiagramRecognizer()
    added = 0
    for node, document in rows:
        try:
            metadata = json.loads(node.metadata_json or "{}")
            if str(metadata.get("language", "")).lower() != "mermaid":
                continue
            location = json.loads(node.source_location_json or "{}")
        except (TypeError, json.JSONDecodeError):
            continue
        diagram = recognizer.recognize(node.text_content, source_type=document.source_type, source_location=location)
        key = (node.id, diagram["content_hash"], diagram["parser_version"])
        if key in existing:
            continue
        heading = location.get("heading_path") or []
        session.add(DiagramRecord(
            owner_id=document.owner_id,
            course_id=document.course_id, document_id=document.id, node_id=node.id, source_asset_id=node.asset_id,
            diagram_type=diagram["diagram_type"], source_type=document.source_type,
            title=str(heading[-1]) if heading else "", content_hash=diagram["content_hash"],
            schema_version=diagram["schema_version"], parser_version=diagram["parser_version"],
            parse_status=diagram["parse_status"], diagram_json=_dump(diagram),
        ))
        existing.add(key)
        added += 1
    session.flush()
    return added


def ensure_formula_records(session) -> int:
    """Backfill deterministic formula records for already persisted source nodes."""
    from ..db.models import FormulaContentRecord, MaterialDocument, MaterialNode
    from .formula_recognition import FormulaRecognizer, normalize_formula

    recognizer = FormulaRecognizer()
    count = 0
    rows = session.query(MaterialNode, MaterialDocument).join(
        MaterialDocument, MaterialNode.document_id == MaterialDocument.id
    ).order_by(MaterialNode.id).all()
    existing_node_ids = {
        node_id for (node_id,) in session.query(FormulaContentRecord.node_id).distinct().all()
    }
    for node, document in rows:
        if node.id in existing_node_ids:
            continue
        try:
            structured = json.loads(node.structured_content_json or "{}")
            source_location = json.loads(node.source_location_json or "{}")
        except (TypeError, json.JSONDecodeError):
            structured, source_location = {}, {}
        formula_source = node.text_content or _dump(structured)
        formulas = [] if node.node_type == "code" else recognizer.recognize(
            formula_source, source_type=document.source_type, source_location=source_location
        )
        if node.node_type == "formula" and not formulas:
            raw_formula = structured.get("latex") or structured.get("mathml") or node.text_content
            if raw_formula:
                formulas = [normalize_formula(
                    str(raw_formula), document.source_type, source_location=source_location
                )]
        for formula in formulas:
            session.add(FormulaContentRecord(
                owner_id=document.owner_id,
                document_id=document.id, node_id=node.id, source_asset_id=node.asset_id,
                source_type=formula.source_type, original_content=formula.original_content,
                latex=formula.latex, mathml=formula.mathml, plain_text=formula.plain_text,
                formula_type=formula.formula_type, variables_json=_dump(formula.variables),
                symbols_json=_dump(formula.symbols), semantic_structure_json=_dump(formula.semantic_structure),
                confidence=formula.confidence, recognition_method=formula.recognition_method,
                source_location_json=_dump(formula.source_location), parse_status=formula.parse_status,
                content_hash=formula.content_hash, parser_version=formula.parser_version,
            ))
            count += 1
    session.flush()
    return count


def ensure_unified_documents(session) -> int:
    """Idempotently create canonical projections for pre-existing courses."""
    from ..db.models import Course, MaterialDocument
    from .md_parser import ParsedChapter, ParsedMaterial, ParsedSection

    courses = session.query(Course).order_by(Course.id).all()
    migrated = 0
    for course in courses:
        if session.query(MaterialDocument.id).filter(MaterialDocument.course_id == course.id).first():
            continue
        try:
            parse_meta = json.loads(course.parse_meta or "{}")
        except (TypeError, json.JSONDecodeError):
            parse_meta = {}
        if not isinstance(parse_meta, dict):
            parse_meta = {}
        source = parse_meta.get("source_document")
        if isinstance(source, dict) and source.get("blocks") is not None:
            source_uri = source.get("original_url") or course.source_file or ""
            unified = adapt_source_document(
                source, source_uri=source_uri, title=source.get("source_name") or course.title,
                source_name=course.source_name, content_version=course.source_sha256 or _json_hash(source),
                imported_at=course.created_at.isoformat() if course.created_at else None,
                parsed_at=course.updated_at.isoformat() if course.updated_at else None,
            )
            document = _save_document(session, course, unified)
            migrated += 1
            continue
        parsed_chapters = []
        for chapter in course.chapters:
            points = [ParsedSection(point.title, 3, content=(point.content or "").splitlines())
                      for point in chapter.knowledge_points]
            parsed_chapters.append(ParsedChapter(chapter.title, chapter.description, points))
        parsed = ParsedMaterial(
            course.title, course.description, parsed_chapters, list(parse_meta.get("warnings", [])),
            dict(parse_meta.get("stats", {})), None, [],
        )
        content_version = course.source_sha256 or _stable_id("legacy", str(course.id), course.updated_at.isoformat() if course.updated_at else "")
        unified = adapt_parsed_material(
            parsed, source_type=course.source_type, source_name=course.source_name,
            source_uri=course.source_file, content_version=content_version,
            imported_at=course.created_at.isoformat() if course.created_at else None,
            parsed_at=course.updated_at.isoformat() if course.updated_at else None,
        )
        unified.parser_version = "legacy-v1"
        unified.parse_status = "legacy_unlocated"
        _attach_point_links(unified, course)
        for node in unified.nodes:
            node.parse_status = "legacy_unlocated"
            node.metadata["legacy_source_missing"] = True
        _save_document(session, course, unified)
        migrated += 1
    return migrated


def get_teaching_material(course, *, point_id: int | None = None, node_id: str | None = None,
                          node_types: set[str] | None = None, page_number: int | None = None,
                          slide_number: int | None = None) -> dict[str, Any]:
    """Read source text, typed nodes, quality and locators through the canonical model."""
    document = getattr(course, "material_document", None)
    if document is None:
        return {"available": False, "teaching_text": "", "nodes": [], "diagrams": [], "source": {}}
    all_nodes = list(document.nodes)
    point_node_ids = None
    if point_id is not None:
        point_node_ids = set()
        for node in all_nodes:
            if node.knowledge_point_id == point_id or any(link.knowledge_point_id == point_id for link in node.point_links):
                point_node_ids.add(node.id)
    candidates = [node for node in all_nodes if point_node_ids is None or node.id in point_node_ids]
    if node_id is not None:
        candidates = [node for node in candidates if node.node_key == node_id]
    if node_types:
        candidates = [node for node in candidates if node.node_type in node_types]
    def location_of(node):
        return json.loads(node.source_location_json or "{}")
    if page_number is not None:
        candidates = [node for node in candidates if location_of(node).get("page_number") == page_number]
    if slide_number is not None:
        candidates = [node for node in candidates if location_of(node).get("slide_number") == slide_number]
    candidates.sort(key=lambda node: node.order_index)
    result_nodes = [{
        "node_id": node.node_key,
        "node_type": node.node_type,
        "order_index": node.order_index,
        "text_content": node.text_content,
        "structured_content": json.loads(node.structured_content_json or "{}"),
        "source_location": location_of(node),
        "parse_quality": node.parse_quality,
        "parse_status": node.parse_status,
        "metadata": json.loads(node.metadata_json or "{}"),
        "asset_id": node.asset_id,
    } for node in candidates]
    teaching_text = "\n\n".join(node["text_content"] for node in result_nodes if node["text_content"].strip())
    diagrams = []
    try:
        from sqlalchemy.orm import object_session
        from ..db.models import DiagramRecord

        db = object_session(course)
        if db is not None:
            rows = db.query(DiagramRecord).filter(DiagramRecord.document_id == document.id).order_by(DiagramRecord.id).all()
            allowed_ids = point_node_ids
            for row in rows:
                if allowed_ids is not None and row.node_id not in allowed_ids:
                    continue
                diagram = json.loads(row.diagram_json or "{}")
                if diagram.get("parse_status") == "parsed":
                    diagrams.append({"title": row.title, "source_location": diagram.get("source_location", {}),
                                     "nodes": diagram.get("nodes", []), "edges": diagram.get("edges", []),
                                     "issues": diagram.get("issues", [])})
    except (TypeError, json.JSONDecodeError):
        diagrams = []
    source_metadata = json.loads(document.metadata_json or "{}")
    source = {
        "document_key": document.document_key,
        "schema_version": document.schema_version,
        "parser_version": document.parser_version,
        "source_type": document.source_type,
        "source_uri": document.source_uri,
        "content_version": document.content_version,
        "parse_status": document.parse_status,
        "parse_summary": json.loads(document.parse_summary_json or "{}"),
        **{key: source_metadata[key] for key in ("original_url", "final_url", "fetched_at") if key in source_metadata},
    }
    return {"available": True, "teaching_text": teaching_text, "nodes": result_nodes, "diagrams": diagrams, "source": source}
