from app.db import SessionLocal
from app.db.models import Course, FormulaContentRecord, MaterialDocument, MaterialNode


def test_markdown_import_persists_formula_with_node_and_source_location(client):
    response = client.post(
        "/api/v1/courses/upload",
        files={"file": ("formula.md", b"# Physics\n\n## Energy\n\nMass energy is $E=mc^2$.\n\n$$F=ma$$\n\n```python\nexample = '$not_a_formula$'\n```", "text/markdown")},
    )
    assert response.status_code == 201, response.text
    course_id = response.json()["data"]["id"]

    with SessionLocal() as session:
        course = session.get(Course, course_id)
        document = session.query(MaterialDocument).filter_by(course_id=course_id).one()
        formulas = session.query(FormulaContentRecord).filter_by(document_id=document.id).order_by(FormulaContentRecord.id).all()
        assert len(formulas) == 2
        assert [item.latex for item in formulas] == ["E=mc^2", "F=ma"]
        assert [item.original_content for item in formulas] == ["$E=mc^2$", "$$F=ma$$"]
        assert all(item.confidence is None for item in formulas)
        assert all(item.source_type == "markdown" for item in formulas)
        assert all(session.get(MaterialNode, item.node_id).document_id == document.id for item in formulas)
        assert all(item.source_location_json for item in formulas)
        assert course is not None


def test_existing_material_nodes_backfill_formula_records_idempotently(client):
    from app.services.unified_material import ensure_formula_records

    response = client.post(
        "/api/v1/courses/upload",
        files={"file": ("backfill.md", b"# Physics\n\n## Energy\n\n$E=mc^2$", "text/markdown")},
    )
    assert response.status_code == 201, response.text
    course_id = response.json()["data"]["id"]

    with SessionLocal() as session:
        document = session.query(MaterialDocument).filter_by(course_id=course_id).one()
        session.query(FormulaContentRecord).filter_by(document_id=document.id).delete()
        session.commit()
        assert ensure_formula_records(session) == 1
        session.commit()
        assert ensure_formula_records(session) == 0
        assert session.query(FormulaContentRecord).filter_by(document_id=document.id).count() == 1
