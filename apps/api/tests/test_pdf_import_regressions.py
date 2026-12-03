"""Regression coverage for scanned textbooks; no private PDF fixture is committed."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from app.services.pdf_parser import _analyze_pdf, _looks_like_heading, classify_page, parse_pdf
from app.services.source_document import project_document


@pytest.mark.parametrize("text", ["页脚", "公众号：羊驼学长 免费分享", "公众号：很长的资料分享账号名称，仅供学习交流，请勿用于商业用途 免费分享"])
def test_sparse_or_watermark_text_over_full_page_image_still_requires_ocr(text):
    result = classify_page(text=text, image_coverage=0.99, column_count=2)
    assert result["page_type"] == "scanned_image"
    assert result["strategy"] == "ocr"


def _raster_with_native_text(tmp_path, text, *, full_page=True, distributed=False, header=False):
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    path = tmp_path / "overlap.pdf"
    writer = canvas.Canvas(str(path), pagesize=(400, 600))
    image = Image.new("RGB", (400, 600), "#eeeeee")
    if full_page:
        writer.drawImage(ImageReader(image), 0, 0, width=400, height=600)
        writer.drawString(20, 15, text)
        if header:
            writer.drawString(20, 570, "Publisher header above a scanned lesson")
        if distributed:
            for y in range(90, 550, 60):
                writer.drawString(20, y, "Reliable native paragraph already extracted.")
    else:
        writer.drawString(20, 570, "Reliable native paragraph outside the image remains intact.")
        writer.drawImage(ImageReader(image), 20, 80, width=360, height=300)
        writer.drawString(30, 95, text)
        if header:
            writer.drawString(30, 360, "Publisher header above a scanned lesson")
        if distributed:
            for y in range(130, 370, 60):
                writer.drawString(30, y, "Reliable native paragraph already extracted.")
    writer.save()
    return path


@pytest.mark.parametrize("full_page", [True, False])
def test_small_native_overlay_does_not_suppress_raster_ocr(tmp_path, monkeypatch, full_page):
    path = _raster_with_native_text(tmp_path, "footer", full_page=full_page)
    calls = []

    def recognize(page, bbox=None):
        calls.append(bbox)
        return [{"text": "Recovered image lesson with useful body text", "confidence": 0.95, "bbox": [20, 20, 200, 40]}]

    monkeypatch.setattr("app.services.pdf_parser._ocr_page", recognize)
    pages, results, warnings = _analyze_pdf(path)
    assert calls
    assert "Recovered image lesson" in pages[0]
    assert results[0]["ocr_blocks"]
    assert not any("no OCR region" in warning for warning in warnings)
    if full_page:
        assert calls == [None]
    else:
        assert calls[0] is not None
        assert "Reliable native paragraph" in pages[0]


@pytest.mark.parametrize("full_page", [True, False])
def test_searchable_raster_with_substantial_text_does_not_reocr(tmp_path, monkeypatch, full_page):
    path = _raster_with_native_text(tmp_path, "Searchable document footer", full_page=full_page, distributed=True)

    def unexpected_ocr(*args, **kwargs):
        pytest.fail("A substantial existing text layer must not be OCRed again")

    monkeypatch.setattr("app.services.pdf_parser._ocr_page", unexpected_ocr)
    pages, results, _ = _analyze_pdf(path)
    assert "Reliable native paragraph" in pages[0]
    assert not results[0]["ocr_blocks"]


def _parse_pages(tmp_path, monkeypatch, pages, *, scanned=False, complex_layout=False):
    path = tmp_path / "textbook.pdf"
    path.write_bytes(b"isolated projection fixture")
    results = []
    for number, text in enumerate(pages, 1):
        results.append({
            "page_number": number,
            "page_type": "scanned_image" if scanned else ("complex_layout" if complex_layout else "native_text"),
            "strategy": "ocr" if scanned else "text",
            "quality": "ocr" if scanned else "normal",
            "native_text": "" if scanned else text,
            "text_blocks": [],
            "ocr_blocks": [{"text": line, "confidence": 0.9, "bbox": [0, 0, 100, 20]} for line in text.splitlines()] if scanned else [],
            "tables": [],
        })
    monkeypatch.setattr("app.services.pdf_parser._analyze_pdf", lambda _: (pages, results, []))
    monkeypatch.setattr("app.services.pdf_parser._render_page_snapshots", lambda *args: ([], {}))
    return parse_pdf(path, "原文件名-高数教材")


@pytest.mark.parametrize("line", ["YUNTU", "BEIJING INSTITUTE OF TECHNOLOGY PRESS", "ISBN978-7-5763-5862-9", "2 f(x)+x2", "1 x = y + z", "公众号：羊驼学长 免费分享"])
def test_publisher_watermark_and_formula_are_not_headings(line):
    assert _looks_like_heading(line)[0] is False


@pytest.mark.parametrize("line,depth", [("第1讲 函数与极限", 1), ("第一章 函数", 1), ("1.1 First topic", 2), ("2 Functions", 1)])
def test_explicit_native_headings_remain_supported(line, depth):
    assert _looks_like_heading(line) == (True, depth)


def test_chapter_only_body_is_not_replaced_by_empty_point(tmp_path, monkeypatch):
    body = "完整正文，不应该只保留开头的一段简介。" * 35 + "末尾内容也要保留。"
    parsed = _parse_pages(tmp_path, monkeypatch, ["Native Course\n第一章 函数\n" + body])
    texts = [point.text for chapter in parsed.chapters for point in chapter.points]
    assert body in "\n".join(texts)
    assert all(texts)
    projected = project_document(parsed.source_document, parsed.assets, parsed.title)
    assert texts == [point.text for chapter in projected.chapters for point in chapter.points]


def test_chapter_intro_before_subsection_survives(tmp_path, monkeypatch):
    intro = "This chapter introduction must remain complete. " * 20
    parsed = _parse_pages(tmp_path, monkeypatch, ["Native Course\n第一章 函数\n" + intro + "\n1.1 Definition\nThe subsection explanation stays here."])
    texts = "\n".join(point.text for chapter in parsed.chapters for point in chapter.points)
    assert intro.strip() in texts
    assert "The subsection explanation stays here." in texts


def _point_pages(parsed):
    page_lookup = {block["id"]: block["source_location"]["page_number"] for block in parsed.source_document["blocks"]}
    return [[page_lookup[key] for key in point.source_block_ids] for chapter in parsed.chapters for point in chapter.points]


def test_identical_text_on_different_pages_does_not_mix_source_references(tmp_path, monkeypatch):
    sentence = "Identical repeated explanation should not merge the source references."
    parsed = _parse_pages(tmp_path, monkeypatch, [sentence, sentence])
    assert _point_pages(parsed) == [[1], [2]]


def test_section_continued_across_pages_keeps_each_source_page(tmp_path, monkeypatch):
    parsed = _parse_pages(tmp_path, monkeypatch, [
        "Native Course\n1.1 First topic\nThe initial explanation belongs to page one.",
        "A wholly different continuation belongs to page two.\n1.2 Second topic\nThe next subsection starts here.",
    ])
    points = [point for chapter in parsed.chapters for point in chapter.points]
    assert [point.title for point in points] == ["1.1 First topic", "1.2 Second topic"]
    assert _point_pages(parsed) == [[1, 2], [2]]
    assert "wholly different continuation" in points[0].text


@pytest.mark.parametrize("scanned,complex_layout", [(True, False), (False, True)])
def test_uncertain_structure_uses_complete_page_sections(tmp_path, monkeypatch, scanned, complex_layout):
    pages = [
        "启航书课包\nYUNTU\nISBN978-7-5763-5862-9\n第一章 函数\n这是第一张原页识别出来的正文。\n公众号：羊驼学长 免费分享",
        "第2讲 极限\n2 f(x)+x2\n这是第二张原页识别出来的正文。",
    ]
    parsed = _parse_pages(tmp_path, monkeypatch, pages, scanned=scanned, complex_layout=complex_layout)
    assert parsed.title == "原文件名-高数教材"
    assert [chapter.title for chapter in parsed.chapters] == ["第 1 页", "第 2 页"]
    assert all(point.text for chapter in parsed.chapters for point in chapter.points)
    assert _point_pages(parsed) == [[1], [2]]
    assert "公众号" not in parsed.chapters[0].points[0].text
    assert "公众号" in parsed.source_document["blocks"][0]["content"]["text"]
    assert any("按页" in warning for warning in parsed.warnings)
    if scanned:
        assert any("公式" in warning and "核对" in warning for warning in parsed.warnings)


def test_blank_page_keeps_own_source_in_page_fallback(tmp_path, monkeypatch):
    parsed = _parse_pages(tmp_path, monkeypatch, ["First page body remains available for study.", "", "Third page text remains available for study."], scanned=True)
    assert [chapter.title for chapter in parsed.chapters] == ["第 1 页", "第 2 页", "第 3 页"]
    assert _point_pages(parsed) == [[1], [2], [3]]
    assert any("正文" in warning and "原页" in warning for warning in parsed.warnings)


@pytest.mark.skipif(not os.environ.get("MASTERY_LAB_TEST_TEXTBOOK_PDF"), reason="Opt-in private 15-page textbook; never commit it as a fixture")
def test_real_textbook_upload_preview_and_confirmation(client):
    from app.db import SessionLocal
    from app.db.models import Course
    from app.services.source_document import source_context
    from app.services import pdf_pages

    path = Path(os.environ["MASTERY_LAB_TEST_TEXTBOOK_PDF"])
    response = client.post("/api/v1/courses/upload", files={"file": (path.name, path.read_bytes(), "application/pdf")})
    assert response.status_code == 201, response.text
    draft = response.json()["data"]
    with SessionLocal() as db:
        course = db.get(Course, draft["id"])
        assert course.title == path.stem
        source = json.loads(course.parse_meta)["source_document"]
        chapters = sorted(course.chapters, key=lambda chapter: chapter.sort_order)
        assert len(chapters) == 15
        summary = []
        for number, chapter in enumerate(chapters, 1):
            assert chapter.title == f"第 {number} 页"
            assert len(chapter.knowledge_points) == 1
            point = chapter.knowledge_points[0]
            assert point.content.strip()
            ids = source["point_sources"][str(point.id)]
            assert [block["source_location"]["page_number"] for block in source["blocks"] if block["id"] in ids] == [number]
            context = source_context(course, point)
            if pdf_pages.point_enabled(course, point):
                assert f"PDF page {number} (" in context
                assert "公式" in context and "未经验证" in context
            else:
                assert f"PDF page {number} (" not in context
            summary.append({"page": number, "body_chars": len(point.content), "ocr_blocks": len(source["pages"][number - 1]["ocr_blocks"])})
        review = pdf_pages.review(course)
        assert len(review["pages"]) == 15
        assert all(p["included"] for p in review["pages"] if p["pageNumber"] >= 7)
        print("REAL_TEXTBOOK_SELECTION=" + json.dumps([{k: p[k] for k in ("pageNumber", "role", "included")} for p in review["pages"]], ensure_ascii=False))
        assert all(len(source["pages"][number - 1]["ocr_blocks"]) > 20 for number in (8, 14))
        assert all(source["pages"][number - 1]["strategy"] == "ocr" for number in (8, 14))
        assert not any("no OCR region" in warning for warning in source["warnings"])
        assert any("公式" in warning for warning in source["warnings"])
        print("REAL_TEXTBOOK_SUMMARY=" + json.dumps({"pages": summary, "warnings": source["warnings"]}, ensure_ascii=False))
    preview_response = client.get(f"/api/v1/courses/{draft['id']}/source-document", params={"limit": 30})
    assert preview_response.status_code == 200
    preview = preview_response.json()["data"]
    assert preview["total"] == 15
    assert len(preview["blocks"]) == 15
    assert all(block["material_refs"] for block in preview["blocks"])
    for number in (8, 14):
        block = next(block for block in preview["blocks"] if block["source_location"]["page_number"] == number)
        image = client.get(f"/api/v1/courses/{draft['id']}/materials/{block['material_refs'][0]}/content")
        assert image.status_code == 200
        assert image.content.startswith(b"\xff\xd8")
    confirmed = client.post(f"/api/v1/courses/{draft['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["data"]["status"] == "active"

def test_ocr_formula_caution_reaches_teaching_context():
    from types import SimpleNamespace
    from app.services.source_document import source_context

    snapshot = {
        "schema_version": 1, "source_name": "scanned-math.pdf", "warnings": [],
        "point_sources": {"7": ["page-1"]},
        "blocks": [{"id": "page-1", "source_location": {
            "page_number": 1, "quality": "ocr", "formula_recognition": "unverified_ocr",
        }}],
    }
    course = SimpleNamespace(parse_meta=json.dumps({"source_document": snapshot}))
    text = source_context(course, SimpleNamespace(id=7))
    assert "公式" in text and "核对" in text
    assert "未经验证" in text

@pytest.mark.parametrize("full_page", [True, False])
def test_long_footer_is_not_a_searchable_body_layer(tmp_path, monkeypatch, full_page):
    path = _raster_with_native_text(tmp_path, "Downloaded from example.org - for personal use only", full_page=full_page)
    calls = []

    def recognize(page, bbox=None):
        calls.append(bbox)
        return [{"text": "Important lesson hidden in the raster body", "confidence": 0.95, "bbox": [20, 20, 200, 40]}]

    monkeypatch.setattr("app.services.pdf_parser._ocr_page", recognize)
    pages, results, _ = _analyze_pdf(path)
    assert calls
    assert "Important lesson hidden" in pages[0]
    if full_page:
        assert results[0]["strategy"] == "ocr"
        assert calls == [None]


@pytest.mark.parametrize("subsection", [False, True])
def test_chapter_title_page_keeps_reference_when_body_starts_next_page(tmp_path, monkeypatch, subsection):
    second_page = "This chapter explanation starts only on the second page."
    if subsection:
        second_page = "1.1 Definition\n" + second_page
    parsed = _parse_pages(tmp_path, monkeypatch, ["1 Functions and transformations", second_page])
    assert _point_pages(parsed) == [[1, 2]]
    projected = project_document(parsed.source_document, parsed.assets, parsed.title)
    assert _point_pages(projected) == [[1, 2]]


@pytest.mark.parametrize("full_page", [True, False])
def test_header_and_footer_without_body_text_still_require_ocr(tmp_path, monkeypatch, full_page):
    path = _raster_with_native_text(tmp_path, "Downloaded for personal use only", full_page=full_page, header=True)
    calls = []

    def recognize(page, bbox=None):
        calls.append(bbox)
        return [{"text": "Raster body between the header and footer", "confidence": 0.95, "bbox": [20, 20, 200, 40]}]

    monkeypatch.setattr("app.services.pdf_parser._ocr_page", recognize)
    pages, results, _ = _analyze_pdf(path)
    assert calls
    assert "Raster body between" in pages[0]
    assert results[0]["ocr_blocks"]
    if full_page:
        assert calls == [None]
