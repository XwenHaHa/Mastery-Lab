from app.services.pdf_parser import classify_page


def test_classifies_native_text_page():
    result = classify_page(text="This is a sufficiently long technical page with extracted text.", image_coverage=0.02)
    assert result["page_type"] == "native_text"
    assert result["strategy"] == "text"
    assert result["quality"] == "normal"


def test_classifies_scanned_page_for_ocr():
    result = classify_page(text="", image_coverage=0.94)
    assert result["page_type"] == "scanned_image"
    assert result["strategy"] == "ocr"


def test_classifies_mixed_page_without_reocr_of_reliable_text():
    result = classify_page(text="Reliable paragraph extracted from the PDF text layer.", image_coverage=0.42)
    assert result["page_type"] == "mixed"
    assert result["strategy"] == "text_with_ocr_regions"


def test_uncertain_and_empty_pages_are_not_silently_skipped():
    uncertain = classify_page(text="x", image_coverage=0.0)
    empty = classify_page(text="", image_coverage=0.0)
    assert uncertain["page_type"] == "uncertain"
    assert uncertain["quality"] == "uncertain"
    assert empty["page_type"] == "empty"
    assert empty["quality"] == "failed"


def test_detects_complex_multi_column_layout():
    result = classify_page(text="Two column content with enough characters to classify confidently.", image_coverage=0.0, column_count=2)
    assert result["page_type"] == "complex_layout"
    assert result["quality"] == "structure_uncertain"


def test_real_local_ocr_reads_raster_pdf(tmp_path):
    from PIL import Image, ImageDraw, ImageFont
    import pdfplumber
    from app.services.pdf_parser import _ocr_page

    image = Image.new("RGB", (1500, 360), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 120)
    draw.text((60, 80), "OpenAI Python 123", fill="black", font=font)
    second = Image.new("RGB", (1500, 360), "white")
    ImageDraw.Draw(second).text((60, 80), "FastAPI Routing 456", fill="black", font=font)
    path = tmp_path / "raster.pdf"
    image.save(path, "PDF", resolution=150, save_all=True, append_images=[second])
    with pdfplumber.open(path) as pdf:
        blocks = _ocr_page(pdf.pages[0])
        page_width, page_height = pdf.pages[0].width, pdf.pages[0].height
    assert blocks
    assert any("OpenAI" in block["text"] or "Python" in block["text"] for block in blocks)
    assert all(0 <= block["confidence"] <= 1 for block in blocks)
    assert all(len(block["bbox"]) == 4 for block in blocks)
    assert all(block["bbox"][2] <= page_width and block["bbox"][3] <= page_height for block in blocks)

    from app.services.pdf_parser import _analyze_pdf, parse_pdf
    analyzed, page_data, _ = _analyze_pdf(path)
    assert analyzed[0]
    assert page_data[0]["quality"] == "ocr"
    parsed = parse_pdf(path, "Raster sample")
    assert parsed.stats["pages"] == 2
    assert all(page["quality"] == "ocr" for page in parsed.source_document["pages"])
    assert [block["source_location"]["page_number"] for block in parsed.source_document["blocks"]] == [1, 2]
    assert parsed.chapters[0].points[0].source_block_ids
    from app.services.source_document import project_document
    projected = project_document(parsed.source_document, parsed.assets, parsed.title)
    assert [[point.source_block_ids for point in chapter.points] for chapter in projected.chapters] == [[point.source_block_ids for point in chapter.points] for chapter in parsed.chapters]


def test_scanned_pdf_upload_preview_and_confirmation(client, tmp_path):
    from PIL import Image, ImageDraw, ImageFont
    from app.db import SessionLocal
    from app.db.models import Course, KnowledgePoint
    from app.services.source_document import source_context

    font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 100)
    pages = []
    for text in ("Python Functions 123", "FastAPI Routing 456"):
        image = Image.new("RGB", (1500, 360), "white")
        ImageDraw.Draw(image).text((60, 80), text, fill="black", font=font)
        pages.append(image)
    path = tmp_path / "scanned.pdf"
    pages[0].save(path, "PDF", resolution=150, save_all=True, append_images=pages[1:])
    response = client.post("/api/v1/courses/upload", files={"file": (path.name, path.read_bytes(), "application/pdf")})
    assert response.status_code == 201, response.text
    draft = response.json()["data"]
    assert draft["sourceType"] == "pdf"
    preview = client.get(f"/api/v1/courses/{draft['id']}/source-document").json()["data"]
    assert preview["total"] == 2
    assert [block["source_location"]["page_number"] for block in preview["blocks"]] == [1, 2]
    assert all(block["source_location"]["quality"] == "ocr" for block in preview["blocks"])
    assert all(block["material_refs"] for block in preview["blocks"])
    image_response = client.get(f"/api/v1/courses/{draft['id']}/materials/{preview['blocks'][0]['material_refs'][0]}/content")
    assert image_response.status_code == 200
    assert image_response.headers["content-type"] == "image/jpeg"
    assert image_response.content.startswith(b"\xff\xd8")
    with SessionLocal() as db:
        course = db.get(Course, draft["id"])
        points = [point for chapter in course.chapters for point in chapter.knowledge_points]
        assert len(points) == 2
        assert all("PDF page" in source_context(course, point) for point in points)
    confirmed = client.post(f"/api/v1/courses/{draft['id']}/confirm")
    assert confirmed.status_code == 200
    assert confirmed.json()["data"]["status"] == "active"



def test_ocr_quality_uses_confidence_not_only_text_length():
    from app.services.pdf_parser import ocr_quality

    assert ocr_quality([{"text": "A sufficiently long recognized line", "confidence": 0.91}]) == "ocr"
    assert ocr_quality([{"text": "A sufficiently long recognized line", "confidence": 0.31}]) == "low_confidence"
    assert ocr_quality([]) == "failed"


def test_heading_based_pages_keep_correct_point_source_mapping(tmp_path, monkeypatch):
    from app.services.pdf_parser import parse_pdf
    from app.services.source_document import project_document

    path = tmp_path / "headings.pdf"
    path.write_bytes(b"fixture")
    pages = ["Course Guide\n1.1 First topic\nFirst concept text with multiple words.", "1.2 Second topic\nSecond concept text with multiple words."]
    results = [{"page_number": page_number, "page_type": "native_text", "strategy": "text", "quality": "normal", "text_blocks": [], "ocr_blocks": [], "tables": []} for page_number in (1, 2)]
    monkeypatch.setattr("app.services.pdf_parser._analyze_pdf", lambda _: (pages, results, []))
    parsed = parse_pdf(path, "Fallback")
    projected = project_document(parsed.source_document, parsed.assets, parsed.title)
    assert [point.title for point in parsed.chapters[0].points] == [point.title for point in projected.chapters[0].points]
    assert [[point.source_block_ids for point in chapter.points] for chapter in parsed.chapters] == [[point.source_block_ids for point in chapter.points] for chapter in projected.chapters]
    source_locations = {block["id"]: block["source_location"]["page_number"] for block in parsed.source_document["blocks"]}
    assert [[source_locations[block_id] for block_id in point.source_block_ids] for point in parsed.chapters[0].points] == [[1], [2]]


def test_mixed_page_keeps_native_and_ocr_runs_separate(tmp_path, monkeypatch):
    from app.services.pdf_parser import parse_pdf

    path = tmp_path / "mixed.pdf"
    path.write_bytes(b"fixture")
    page_text = "Native heading and paragraph\nOCR-only figure label"
    page = {"page_number": 1, "page_type": "mixed", "strategy": "text_with_ocr_regions", "quality": "partial",
            "native_text": "Native heading and paragraph", "text_blocks": [],
            "ocr_blocks": [{"text": "OCR-only figure label", "confidence": 0.88, "bbox": [1, 2, 3, 4]}], "tables": []}
    monkeypatch.setattr("app.services.pdf_parser._analyze_pdf", lambda _: ([page_text], [page], []))
    parsed = parse_pdf(path, "Fallback")
    runs = parsed.source_document["blocks"][0]["content"]["runs"]
    assert [(run["source"], run["text"]) for run in runs] == [
        ("native", "Native heading and paragraph"), ("ocr", "OCR-only figure label")
    ]
