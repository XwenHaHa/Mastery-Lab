import pytest

from app.services.md_parser import parse_markdown
from app.services.unified_material import adapt_parsed_material, adapt_source_document


def test_source_adapter_normalizes_types_locations_and_preserves_original_payload():
    source = {
        "schema_version": 1,
        "parser_version": "pdf-v2",
        "document_id": "pdf-document-v1",
        "source_type": "pdf",
        "source_name": "lesson.pdf",
        "warnings": ["OCR ?????"],
        "pages": [{"page_number": 3, "quality": "ocr"}],
        "blocks": [
            {
                "id": "heading-1",
                "content_type": "heading",
                "content": {"text": "Functions", "runs": [{"text": "Functions", "bold": True}]},
                "hierarchy": [{"id": "heading-1", "level": 1, "title": "Functions"}],
                "order_index": 0,
                "source_location": {"page_number": 3, "quality": "ocr", "bounding_box": [1, 2, 3, 4], "text_blocks": [{"text": "Functions", "confidence": 0.81}]},
                "material_refs": [],
                "metadata": {"parser_extra": "kept"},
            },
            {
                "id": "code-1",
                "content_type": "code_block",
                "content": {"text": "def add(a, b):\n    return a + b"},
                "hierarchy": [{"id": "heading-1", "level": 1, "title": "Functions"}],
                "order_index": 1,
                "source_location": {"page_number": 3, "block_index": 2, "quality": "ocr", "bounding_box": [1, 2, 3, 4]},
                "material_refs": [42],
                "metadata": {"language": "python"},
            },
            {
                "id": "future-node",
                "content_type": "diagram_custom",
                "content": {"nodes": [{"id": "a"}], "custom": True},
                "hierarchy": [],
                "order_index": 2,
                "source_location": {"page_number": 3},
                "material_refs": [],
                "metadata": {"vendor_data": {"x": 1}},
            },
        ],
        "point_sources": {"7": ["heading-1", "code-1"]},
    }

    document = adapt_source_document(source, source_uri="courses/lesson.pdf", title="Functions")
    by_id = {node.node_key: node for node in document.nodes}

    assert document.schema_version == 1
    assert document.parser_version == "pdf-v2"
    assert by_id["heading-1"].node_type == "heading"
    assert by_id["code-1"].node_type == "code"
    assert by_id["code-1"].parent_key == "heading-1"
    assert by_id["code-1"].asset_id == 42
    assert by_id["code-1"].source_location["source_type"] == "pdf"
    assert by_id["code-1"].source_location["page_number"] == 3
    assert by_id["code-1"].source_location["bounding_box"] == [1, 2, 3, 4]
    assert by_id["code-1"].parse_quality == "ocr"
    assert by_id["future-node"].node_type == "unknown"
    assert by_id["future-node"].metadata["original_type"] == "diagram_custom"
    assert by_id["future-node"].structured_content["nodes"] == [{"id": "a"}]
    assert document.source_snapshot == source


def test_markdown_adapter_builds_typed_nodes_without_inventing_line_numbers():
    parsed = parse_markdown(
        "# Python Basics\n\n## Functions\n\n### Define\nA function reuses logic.\n\n```python\ndef add(a, b):\n    return a + b\n```",
        "lesson.md",
    )
    document = adapt_parsed_material(
        parsed,
        source_type="markdown",
        source_name="lesson.md",
        source_uri="courses/lesson.md",
        content_version="sha256:abc",
    )

    assert document.source_type == "markdown"
    assert document.content_version == "sha256:abc"
    assert {node.node_type for node in document.nodes} >= {"document", "chapter", "section", "paragraph", "code"}
    code = next(node for node in document.nodes if node.node_type == "code")
    assert code.metadata["language"] == "python"
    assert "def add(a, b):" in code.text_content
    assert code.source_location["source_uri"] == "courses/lesson.md"
    assert code.source_location["paragraph_index"] is None
    assert code.source_location["locator_metadata"]["position"] == "not-available"


def test_source_adapter_preserves_nested_table_cells_and_web_snapshot_fields():
    source = {
        "schema_version": 1,
        "parser_version": "web-v1",
        "document_id": "web-doc",
        "source_type": "web",
        "source_name": "Web Course",
        "original_url": "https://example.org/original",
        "final_url": "https://example.org/final",
        "fetched_at": "2026-12-01T00:00:00+00:00",
        "encoding": "utf-8",
        "blocks": [{
            "id": "table-1",
            "content_type": "table",
            "content": {"rows": 1, "columns": 1, "cells": [{"row": 1, "column": 1, "row_span": 1, "col_span": 1, "blocks": [{"id": "cell-text", "content_type": "paragraph", "content": {"text": "cell value"}, "source_location": {"row": 1, "column": 1}, "metadata": {}}]}]},
            "source_location": {"part": "web", "block_index": 4, "url": "https://example.org/final"},
            "hierarchy": [],
            "order_index": 4,
            "material_refs": [],
            "metadata": {},
        }],
    }
    document = adapt_source_document(source, source_uri=source["original_url"], title="Web Course")
    nodes = {node.node_key: node for node in document.nodes}
    assert nodes["table-1"].node_type == "table"
    assert nodes["table-1:r1:c1"].node_type == "table_cell"
    assert nodes["cell-text"].parent_key == "table-1:r1:c1"
    assert nodes["cell-text"].text_content == "cell value"
    assert document.metadata["original_url"] == source["original_url"]
    assert document.metadata["final_url"] == source["final_url"]
    assert document.metadata["fetched_at"] == source["fetched_at"]


def test_source_adapter_does_not_mark_failed_or_uncertain_content_as_parsed():
    source = {
        "schema_version": 1,
        "parser_version": "pdf-v2",
        "document_id": "quality-fixture",
        "source_type": "pdf",
        "blocks": [
            {"id": "failed-page", "content_type": "paragraph", "content": {"text": ""}, "source_location": {"page_number": 1, "quality": "failed"}},
            {"id": "uncertain-page", "content_type": "paragraph", "content": {"text": "partial OCR text"}, "source_location": {"page_number": 2, "quality": "low_confidence"}},
            {"id": "good-page", "content_type": "paragraph", "content": {"text": "native PDF text"}, "source_location": {"page_number": 3, "quality": "normal"}},
        ],
    }

    document = adapt_source_document(source, source_uri="lesson.pdf", title="Lesson")
    nodes = {node.node_key: node for node in document.nodes}

    assert nodes["failed-page"].parse_status == "unparsed"
    assert nodes["uncertain-page"].parse_status == "needs_review"
    assert nodes["good-page"].parse_status == "parsed"


@pytest.mark.parametrize(
    ("status", "notice"),
    [
        ("unparsed", "Do not claim to have read or understood"),
        ("needs_review", "uncertain extraction quality"),
    ],
)
def test_teaching_context_discloses_unreliable_source_nodes(status, notice):
    from app.services.teaching_prompt import _format_unified_node

    rendered = _format_unified_node({
        "node_type": "paragraph",
        "source_location": {"source_uri": "lesson.pdf", "page_number": 2},
        "parse_quality": "failed" if status == "unparsed" else "low_confidence",
        "parse_status": status,
    })

    assert notice in rendered


def test_web_import_persists_nodes_and_teaching_reader_filters_by_point(client, monkeypatch):
    from app.db import SessionLocal
    from app.db.models import Course, MaterialDocument, MaterialNode
    from app.services.unified_material import get_teaching_material
    from app.services.web_fetcher import FetchResponse

    html = b"<html><head><title>Canonical</title></head><body><main><h1>Canonical</h1><h2>Code</h2><pre><code class='language-python'>print(42)</code></pre></main></body></html>"
    monkeypatch.setattr("app.api.v1.courses.fetch_url", lambda url: FetchResponse(200, {"content-type": "text/html; charset=utf-8"}, html, "https://docs.example/canonical"))
    imported = client.post("/api/v1/courses/import-url", json={"url": "https://docs.example/canonical"})
    assert imported.status_code == 201, imported.text
    course_id = imported.json()["data"]["id"]

    with SessionLocal() as session:
        course = session.get(Course, course_id)
        document = session.query(MaterialDocument).filter_by(course_id=course_id).one()
        nodes = session.query(MaterialNode).filter_by(document_id=document.id).all()
    code_nodes = [node for node in nodes if node.node_type == "code"]
    point_id = code_nodes[0].knowledge_point_id
    point = next(point for chapter in course.chapters for point in chapter.knowledge_points if point.id == point_id)
    teaching = get_teaching_material(course, point_id=point_id, node_types={"code"})

    assert document.schema_version == 1
    assert document.parser_version == "web-v1"
    assert code_nodes and code_nodes[0].text_content == "print(42)"
    assert code_nodes[0].knowledge_point_id == point_id
    assert teaching["nodes"] and all(node["node_type"] == "code" for node in teaching["nodes"])
    assert teaching["nodes"][0]["source_location"]["source_uri"] == "https://docs.example/canonical"

    with SessionLocal() as session:
        course = session.get(Course, course_id)
        point = next(point for chapter in course.chapters for point in chapter.knowledge_points if point.id == point_id)
        from app.services.teaching_prompt import build_context_block

        context = build_context_block(course, point.chapter, point)
    assert "print(42)" in context
    assert "Unified material node" in context
    assert "https://docs.example/canonical" in context


def test_legacy_document_migration_is_idempotent_and_keeps_learning_rows(client, db):
    from app.db.models import Chapter, Course, KnowledgePoint, MaterialDocument, MaterialNode, LearningSession
    from app.services.unified_material import ensure_unified_documents

    course = Course(title="legacy course", status="active", source_type="markdown", source_name="old.md", source_file="courses/old.md", parse_meta="{}")
    chapter = Chapter(title="legacy chapter", sort_order=0)
    chapter.knowledge_points.append(KnowledgePoint(title="legacy point", content="retained body", sort_order=0))
    course.chapters.append(chapter)
    db.add(course)
    db.flush()
    point = chapter.knowledge_points[0]
    learning = LearningSession(course_id=course.id, knowledge_point_id=point.id)
    db.add(learning)
    db.commit()
    course_id = course.id
    point_id = point.id
    session_id = learning.id

    ensure_unified_documents(db)
    ensure_unified_documents(db)
    document = db.query(MaterialDocument).filter_by(course_id=course_id).one()
    assert document.owner_id == db.info["owner_id"]
    nodes = db.query(MaterialNode).filter_by(document_id=document.id).all()
    assert document.parser_version == "legacy-v1"
    assert any(node.knowledge_point_id == point_id and node.text_content == "retained body" for node in nodes)
    assert db.get(LearningSession, session_id) is not None
    assert db.query(MaterialDocument).filter_by(course_id=course_id).count() == 1


def test_representative_local_material_fixtures_adapt_to_canonical_nodes():
    from pathlib import Path

    from app.services.docx_parser import parse_docx
    from app.services.pdf_parser import parse_pdf
    from app.services.pptx_parser import parse_pptx
    from app.services.unified_material import adapt_parsed_material
    from app.services.web_parser import parse_web_html

    repository = Path(__file__).resolve().parents[3]
    docx_dir = repository / 'docs/qa/fixtures/docx'
    pptx_dir = repository / 'docs/qa/fixtures/pptx'
    pdf_dir = Path(__file__).parent / 'fixtures/pdf_p23'
    parsed_samples = [
        (parse_docx(docx_dir / '01-basic.docx', 'basic'), 'docx', 'basic.docx'),
        (parse_docx(docx_dir / '02-lists-tables-images.docx', 'complex'), 'docx', 'complex.docx'),
        (parse_pptx(pptx_dir / '02-complex.pptx', 'deck'), 'pptx', 'complex.pptx'),
        (parse_pdf(pdf_dir / '01_native_text.pdf', 'native'), 'pdf', 'native.pdf'),
        (parse_pdf(pdf_dir / '02_scanned.pdf', 'scanned'), 'pdf', 'scanned.pdf'),
        (parse_pdf(pdf_dir / '05_two_column.pdf', 'columns'), 'pdf', 'columns.pdf'),
        (parse_web_html(
            '<html><head><title>Fixture</title></head><body><main><h1>Fixture</h1><h2>Code</h2>'
            '<pre><code class="language-python">print(42)</code></pre></main></body></html>',
            original_url='https://docs.example/source', final_url='https://docs.example/snapshot',
            fetched_at='2026-12-01T00:00:00+00:00', status_code=200,
        ), 'web', 'web-fixture'),
        (parse_markdown(chr(10).join(['# Lesson', '', '## Code', '', '```python', 'print(42)', '```']), 'lesson.md'), 'markdown', 'lesson.md'),
    ]

    documents = [
        adapt_parsed_material(
            parsed, source_type=source_type, source_name=name, source_uri=name,
            content_version=f'test:{name}',
        )
        for parsed, source_type, name in parsed_samples
    ]

    assert [document.source_type for document in documents] == [
        'docx', 'docx', 'pptx', 'pdf', 'pdf', 'pdf', 'web', 'markdown'
    ]
    assert all(document.schema_version == 1 and document.nodes for document in documents)
    assert all(node.source_location['source_type'] == document.source_type
               for document in documents for node in document.nodes)
    assert any(node.node_type == 'table' for node in documents[1].nodes)
    assert any(
        run.get('image_key')
        for node in documents[1].nodes
        for run in node.structured_content.get('runs', [])
    )
    assert any(node.node_type == 'slide' for node in documents[2].nodes)
    assert any(node.parse_quality for node in documents[4].nodes)
    assert documents[6].metadata['original_url'] == 'https://docs.example/source'
    assert documents[6].metadata['final_url'] == 'https://docs.example/snapshot'
    assert any(node.node_type == 'code' for node in documents[7].nodes)



def test_p26_real_material_samples_preserve_expected_structure_and_content():
    from pathlib import Path

    from app.services.docx_parser import parse_docx
    from app.services.md_parser import parse_markdown
    from app.services.pdf_parser import parse_pdf
    from app.services.pptx_parser import parse_pptx
    from app.services.web_parser import parse_web_html

    fixtures = Path(__file__).parent / "fixtures" / "materials"
    markdown = parse_markdown((fixtures / "markdown" / "python-basics.md").read_text(encoding="utf-8-sig"), "python-basics.md")
    assert markdown.stats["codeBlocks"] == 3
    assert all(any(token in point.text for chapter in markdown.chapters for point in chapter.points) for token in ("price = 37", "books =", "if "))

    word = parse_docx(fixtures / "docx" / "structure-and-media.docx", "structure-and-media.docx")
    word_blocks = word.source_document["blocks"]
    assert word.stats["images"] == 1
    assert word.stats["tables"] == 2
    assert any(block["content_type"] == "table" for block in word_blocks)

    slides = parse_pptx(fixtures / "pptx" / "complex.pptx", "complex.pptx")
    assert slides.stats["images"] == 2
    assert slides.stats["tables"] == 1
    assert any(block["source_location"].get("slide_number") == 1 for block in slides.source_document["blocks"])

    native_pdf = parse_pdf(fixtures / "pdf" / "native-text.pdf", "native-text.pdf")
    assert native_pdf.stats["pages"] == 1
    assert native_pdf.source_document["blocks"][0]["source_location"]["page_number"] == 1
    assert any("add" in point.text for chapter in native_pdf.chapters for point in chapter.points)

    web_path = fixtures / "web" / "python-functions.html"
    web = parse_web_html(
        web_path.read_text(encoding="utf-8-sig"),
        original_url="https://example.test/python-functions",
        final_url="https://example.test/python-functions",
        fetched_at="2026-12-01T00:00:00+00:00",
        status_code=200,
    )
    assert web.title == "Python Functions"
    assert any(block["content_type"] == "table" for block in web.source_document["blocks"])
    assert any(block["content_type"] == "code_block" for block in web.source_document["blocks"])


def test_docx_image_nodes_link_to_persisted_course_assets(client):
    from pathlib import Path

    from app.db import SessionLocal
    from app.db.models import Material, MaterialDocument, MaterialNode

    fixture = Path(__file__).resolve().parents[3] / 'docs/qa/fixtures/docx/02-lists-tables-images.docx'
    response = client.post(
        '/api/v1/courses/upload',
        files={'file': (fixture.name, fixture.read_bytes(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')},
    )
    assert response.status_code == 201, response.text
    course_id = response.json()['data']['id']

    with SessionLocal() as session:
        document = session.query(MaterialDocument).filter_by(course_id=course_id).one()
        linked_nodes = session.query(MaterialNode).filter(
            MaterialNode.document_id == document.id,
            MaterialNode.asset_id.is_not(None),
        ).all()
        assets = session.query(Material).filter_by(course_id=course_id).all()
        asset_ids = {asset.id for asset in assets}

    assert linked_nodes
    assert all(node.asset_id in asset_ids for node in linked_nodes)
    import json

    assert any('image_key' in json.loads(asset.source_ref) for asset in assets)


def test_pptx_pdf_and_markdown_uploads_persist_nodes_for_teaching(client):
    from pathlib import Path

    from app.db import SessionLocal
    from app.db.models import Course, MaterialDocument, MaterialNode
    from app.services.teaching_prompt import build_context_block

    repository = Path(__file__).resolve().parents[3]
    samples = [
        (repository / 'docs/qa/fixtures/pptx/02-complex.pptx', 'application/vnd.openxmlformats-officedocument.presentationml.presentation'),
        (Path(__file__).parent / 'fixtures/pdf_p23/01_native_text.pdf', 'application/pdf'),
        (repository / 'docs/qa/fixtures/p13-python.md', 'text/markdown'),
    ]
    for sample, content_type in samples:
        response = client.post(
            '/api/v1/courses/upload',
            files={'file': (sample.name, sample.read_bytes(), content_type)},
        )
        assert response.status_code == 201, f'{sample.name}: {response.text}'
        course_id = response.json()['data']['id']
        with SessionLocal() as session:
            course = session.get(Course, course_id)
            document = session.query(MaterialDocument).filter_by(course_id=course_id).one()
            nodes = session.query(MaterialNode).filter_by(document_id=document.id).all()
            point = next(point for chapter in course.chapters for point in chapter.knowledge_points)
            context = build_context_block(course, point.chapter, point)
            assert document.source_type == course.source_type
            assert nodes
            assert '[统一教材节点与原文定位]' in context
            assert f'source: {document.source_uri}' in context
