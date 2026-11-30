from pathlib import Path
import re

import pytest

from app.services.pdf_parser import MAX_PDF_PAGES, PdfNoTextError, _analyze_pdf, parse_pdf

FIXTURES = Path(__file__).parent / "fixtures" / "pdf_p23"


@pytest.mark.parametrize(
    ("filename", "expected_type", "required_text"),
    [
        ("01_native_text.pdf", "native_text", "reusable instructions"),
        ("02_scanned.pdf", "scanned_image", "Python"),
        ("03_mixed.pdf", "mixed", "native text remains native"),
        ("04_table_formula.pdf", "native_text", "Σ(i)=n(n+1)/2"),
        ("05_two_column.pdf", "complex_layout", "LEFT COLUMN START"),
    ],
)
def test_representative_pdf_samples_parse(filename, expected_type, required_text):
    pages, page_results, warnings = _analyze_pdf(FIXTURES / filename)
    assert pages and page_results, warnings
    assert page_results[0]["page_type"] == expected_type
    assert required_text in re.sub(r"\s+", " ", " ".join(pages))
    assert page_results[0]["page_number"] == 1


def test_scanned_sample_runs_real_chinese_ocr_with_confidence_and_coordinates():
    pages, results, _ = _analyze_pdf(FIXTURES / "02_scanned.pdf")
    assert "路由" in pages[1]
    blocks = results[1]["ocr_blocks"]
    assert blocks and all(0 <= block["confidence"] <= 1 for block in blocks)
    assert all(len(block["bbox"]) == 4 for block in blocks)

def test_table_formula_sample_retains_table_and_formula_candidates():
    _, results, _ = _analyze_pdf(FIXTURES / "04_table_formula.pdf")
    assert results[0]["tables"]
    assert results[0]["tables"][0]["data"][0] == ["Input", "Output"]
    assert any("=" in candidate["text"] for candidate in results[0]["formula_candidates"])


def test_two_column_sample_preserves_column_reading_order():
    pages, results, _ = _analyze_pdf(FIXTURES / "05_two_column.pdf")
    text = pages[0]
    assert results[0]["page_type"] == "complex_layout"
    assert text.index("LEFT COLUMN START") < text.index("LEFT COLUMN END")
    assert text.index("RIGHT COLUMN START") < text.index("RIGHT COLUMN END")


@pytest.mark.parametrize("filename", ["06_corrupt.pdf", "07_empty.pdf", "08_encrypted.pdf"])
def test_invalid_pdf_samples_fail_with_clear_error(filename):
    with pytest.raises(PdfNoTextError):
        parse_pdf(FIXTURES / filename, "Invalid sample")


def test_page_limit_rejects_oversized_document(tmp_path):
    from reportlab.pdfgen import canvas

    path = tmp_path / "over_limit.pdf"
    output = canvas.Canvas(str(path))
    for _ in range(MAX_PDF_PAGES + 1):
        output.drawString(72, 720, "Page limit sample")
        output.showPage()
    output.save()
    with pytest.raises(PdfNoTextError, match="exceeds the local processing limit"):
        _analyze_pdf(path)








def test_mixed_pdf_sample_upload_preview_keeps_native_and_ocr_sources(client):
    path = FIXTURES / "03_mixed.pdf"
    response = client.post(
        "/api/v1/courses/upload",
        files={"file": (path.name, path.read_bytes(), "application/pdf")},
    )
    assert response.status_code == 201, response.text
    draft = response.json()["data"]
    preview_response = client.get(f"/api/v1/courses/{draft['id']}/source-document")
    assert preview_response.status_code == 200
    import json
    from app.db import SessionLocal
    from app.db.models import Course

    preview_blocks = preview_response.json()["data"]["blocks"]
    assert preview_blocks and all(block["source_location"]["page_number"] == 1 for block in preview_blocks)
    with SessionLocal() as db:
        course = db.get(Course, draft["id"])
        source = json.loads(course.parse_meta)["source_document"]
    runs = [run for block in source["blocks"] for run in block["content"].get("runs", [])]
    assert any(run.get("source") == "native" and "native text remains native" in run["text"] for run in runs)
    assert any(run.get("source") == "ocr" and "789" in run["text"] for run in runs)





def test_ocr_failure_is_reported_without_dropping_the_page(monkeypatch):
    monkeypatch.setattr("app.services.pdf_parser._ocr_page", lambda page, bbox=None: [])
    pages, results, warnings = _analyze_pdf(FIXTURES / "02_scanned.pdf")
    assert len(results) == 2
    assert [page["page_number"] for page in results] == [1, 2]
    assert all(page["quality"] == "failed" for page in results)
    assert sum("OCR found no text" in warning for warning in warnings) == 2

