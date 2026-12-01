from app.services.diagram_recognition import DiagramRecognizer, validate_diagram


def test_mermaid_flowchart_preserves_ids_labels_shapes_edges_and_branch_conditions():
    source = """flowchart TD
    start((Start)) --> check{Ready?}
    check -->|yes| work[Build]
    check -->|no| wait[Wait]
    work --> done((Done))
    wait --> check
    """
    diagram = DiagramRecognizer().recognize(source, source_type="markdown", source_location={"heading_path": ["Build"]})

    assert diagram["diagram_type"] == "flowchart"
    assert diagram["layout_direction"] == "TB"
    assert [(node["id"], node["label"], node["node_type"]) for node in diagram["nodes"]] == [
        ("start", "Start", "start"), ("check", "Ready?", "decision"),
        ("work", "Build", "process"), ("wait", "Wait", "process"), ("done", "Done", "end"),
    ]
    assert [(edge["source"], edge["target"], edge["label"]) for edge in diagram["edges"]] == [
        ("start", "check", ""), ("check", "work", "yes"), ("check", "wait", "no"),
        ("work", "done", ""), ("wait", "check", ""),
    ]
    assert diagram["source_location"]["heading_path"] == ["Build"]
    assert validate_diagram(diagram)["valid"] is True


def test_invalid_references_and_flow_without_end_are_warnings_not_silent_success():
    diagram = {
        "diagram_type": "flowchart",
        "nodes": [{"id": "begin", "node_type": "start", "label": "Start"}],
        "edges": [{"source": "begin", "target": "missing", "label": ""}],
    }
    report = validate_diagram(diagram)

    assert report["valid"] is False
    assert any(issue["code"] == "edge_target_missing" for issue in report["issues"])
    assert any(issue["code"] == "flow_without_end" for issue in report["issues"])


def test_architecture_graph_does_not_require_start_or_end_nodes():
    report = validate_diagram({
        "diagram_type": "architecture",
        "nodes": [{"id": "api", "node_type": "component", "label": "API"},
                  {"id": "db", "node_type": "database", "label": "DB"}],
        "edges": [{"source": "api", "target": "db", "edge_type": "depends_on"}],
    })
    assert report["valid"] is True
    assert not any(issue["code"] in {"flow_without_start", "flow_without_end"} for issue in report["issues"])


def test_unsupported_mermaid_construct_is_marked_partial_and_keeps_source():
    source = "stateDiagram-v2\n[*] --> Idle\nIdle --> Busy : run"
    diagram = DiagramRecognizer().recognize(source, source_type="web")
    assert diagram["source_content"] == source
    assert diagram["diagram_type"] == "state_diagram"
    assert diagram["parse_status"] == "unsupported"
    assert diagram["nodes"] == []


def test_mermaid_import_persists_diagram_with_canonical_source_link(db, seeded, client):
    import json

    from app.db.models import DiagramRecord
    from app.services.course_service import list_diagrams
    from app.services.md_parser import parse_markdown
    from app.services.unified_material import persist_unified_document

    markdown = "# Diagram lesson\n\n## Build flow\n\n```mermaid\nflowchart TD\nstart((Start)) --> done((Done))\n```"
    parsed = parse_markdown(markdown, "diagram.md")
    document = persist_unified_document(
        db, seeded["course"], parsed, source_name="diagram.md", source_uri="diagram.md", content_version="sha256:diagram"
    )
    db.commit()

    records = db.query(DiagramRecord).filter(DiagramRecord.document_id == document.id).all()
    assert len(records) == 1
    assert records[0].course_id == seeded["course"].id
    assert records[0].content_hash
    payload = list_diagrams(db, seeded["course"].id)
    assert payload[0]["nodes"][0]["label"] == "Start"
    assert payload[0]["source_content"].startswith("flowchart TD")
    response = client.get(f"/api/v1/courses/{seeded['course'].id}/diagrams")
    assert response.status_code == 200
    assert response.json()["data"][0]["id"] == records[0].id
    preview = client.get(f"/api/v1/courses/{seeded['course'].id}/source-document", params={"pointId": seeded["point"].id})
    assert preview.status_code == 200
    assert preview.json()["data"]["diagrams"][0]["id"] == records[0].id


def test_non_mermaid_code_is_not_persisted_as_a_diagram(db, seeded):
    from app.db.models import DiagramRecord
    from app.services.md_parser import parse_markdown
    from app.services.unified_material import persist_unified_document

    parsed = parse_markdown("# Python\n\n```python\nprint('hello')\n```", "code.md")
    persist_unified_document(
        db, seeded["course"], parsed, source_name="code.md", source_uri="code.md", content_version="sha256:code"
    )
    db.commit()
    assert db.query(DiagramRecord).filter(DiagramRecord.course_id == seeded["course"].id).count() == 0


def test_diagram_structure_is_included_in_teaching_material_context(db, seeded):
    from app.services.md_parser import parse_markdown
    from app.services.unified_material import get_teaching_material, persist_unified_document

    parsed = parse_markdown("# Flow\n\n## Diagram\n\n```mermaid\nflowchart TD\nstart((Start)) --> done((Done))\n```", "flow.md")
    persist_unified_document(
        db, seeded["course"], parsed, source_name="flow.md", source_uri="flow.md", content_version="sha256:flow-context"
    )
    db.commit()
    db.expire(seeded["course"], ["material_document"])
    from app.db.models import DiagramRecord
    assert db.query(DiagramRecord).filter(DiagramRecord.course_id == seeded["course"].id).count() == 1
    context = get_teaching_material(seeded["course"])
    assert context["available"] is True
    assert context["diagrams"], context
    assert context["diagrams"][0]["nodes"][0]["label"] == "Start"
    from app.services.teaching_prompt import build_context_block
    prompt_context = build_context_block(seeded["course"], seeded["chapter"], seeded["point"])
    assert "[Verified source diagram structures]" in prompt_context
    assert '"label":"Start"' in prompt_context


def test_existing_mermaid_nodes_are_backfilled_once(db, seeded):
    from app.services.unified_material import ensure_diagram_records, persist_unified_document
    from app.services.md_parser import parse_markdown

    parsed = parse_markdown("# Flow\n\n## Diagram\n\n```mermaid\nflowchart LR\na((Start)) --> b((Done))\n```", "old.md")
    persist_unified_document(
        db, seeded["course"], parsed, source_name="old.md", source_uri="old.md", content_version="sha256:old"
    )
    db.commit()
    assert ensure_diagram_records(db) == 0
    assert ensure_diagram_records(db) == 0
