"""Page-aware PDF parsing with local OCR and traceable source locations."""

from __future__ import annotations

import hashlib
import io
import re
import uuid
from pathlib import Path

from .md_parser import ParsedMaterial
from .pdf_structure import _looks_like_heading, build_pdf_structure, clean_course_text

MIN_TEXT_CHARS = 20
MAX_PDF_PAGES = 300


class PdfNoTextError(RuntimeError):
    """PDF has no usable text after native extraction and local OCR."""


def classify_page(*, text: str, image_coverage: float, column_count: int = 1, sparse_native_layer: bool = False) -> dict:
    clean_text = re.sub(r"\s+", "", clean_course_text(text or ""))
    # A footer/watermark does not make a full-page scan searchable. Check this
    # before column detection, which can mistake sparse overlays for columns.
    if (len(clean_text) < MIN_TEXT_CHARS or sparse_native_layer) and image_coverage >= 0.55:
        return {"page_type": "scanned_image", "strategy": "ocr", "quality": "ocr_pending"}
    if column_count > 1 and len(clean_text) >= MIN_TEXT_CHARS:
        return {"page_type": "complex_layout", "strategy": "layout_text", "quality": "structure_uncertain"}
    if clean_text and image_coverage >= 0.2:
        return {"page_type": "mixed", "strategy": "text_with_ocr_regions", "quality": "partial"}
    if len(clean_text) >= MIN_TEXT_CHARS:
        return {"page_type": "native_text", "strategy": "text", "quality": "normal"}
    if not clean_text and image_coverage == 0:
        return {"page_type": "empty", "strategy": "none", "quality": "failed"}
    return {"page_type": "uncertain", "strategy": "review", "quality": "uncertain"}


def _merge_page_text(native: str, ocr_blocks: list[dict]) -> str:
    """Deduplicate exact cross-layer lines; keep the original layers separately."""
    native_lines = {re.sub(r"\s+", "", line) for line in native.splitlines() if line.strip()}
    additions = [block["text"] for block in ocr_blocks
                 if re.sub(r"\s+", "", block["text"]) not in native_lines]
    return "\n".join([native.strip(), *additions]).strip()


def _column_count(words: list[dict], page_width: float) -> int:
    centers = sorted((float(word["x0"]) + float(word["x1"])) / 2 for word in words)
    if len(centers) < 12:
        return 1
    gaps = [(centers[index + 1] - centers[index], index) for index in range(len(centers) - 1)]
    gap, split = max(gaps, default=(0.0, 0))
    return 2 if gap > page_width * 0.16 and split > len(centers) * 0.2 and split < len(centers) * 0.8 else 1


def _has_body_text_layer(words: list[dict], bbox: tuple[float, float, float, float]) -> bool:
    """Conservatively distinguish a searchable image from header/footer overlays.

    Character count alone is insufficient, as is the total vertical span of a
    header plus footer. Require text centers in at least three of five vertical
    bands, spanning at least 40% of the target image/page height. This is only a
    routing heuristic, not a guarantee that the native layer covers every word.
    """
    x0, top, x1, bottom = bbox
    height = bottom - top
    if x1 <= x0 or height <= 0:
        return False
    overlapping = [word for word in words if word.get("text", "").strip()
                   and min(float(word["x1"]), x1) > max(float(word["x0"]), x0)
                   and min(float(word["bottom"]), bottom) > max(float(word["top"]), top)]
    text = clean_course_text(" ".join(word["text"] for word in overlapping))
    if len(re.sub(r"\s+", "", text)) < MIN_TEXT_CHARS:
        return False
    centers = [min(1.0, max(0.0, ((float(word["top"]) + float(word["bottom"])) / 2 - top) / height))
               for word in overlapping]
    bands = {min(4, int(center * 5)) for center in centers}
    return len(bands) >= 3 and max(centers) - min(centers) >= 0.4


def _ocr_page(page, bbox: tuple[float, float, float, float] | None = None) -> list[dict]:
    try:
        from rapidocr_onnxruntime import RapidOCR
        import numpy as np
    except ImportError as exc:
        raise PdfNoTextError("Local OCR dependencies are unavailable; install apps/api/requirements.txt") from exc
    if not hasattr(_ocr_page, "engine"):
        _ocr_page.engine = RapidOCR()
    target = page.crop(bbox) if bbox is not None else page
    resolution = min(180, 2200 * 72 / max(float(target.width), float(target.height), 1))
    image = target.to_image(resolution=resolution).original.convert("RGB")
    result, _ = _ocr_page.engine(np.asarray(image))
    blocks = []
    for item in result or []:
        box, text, confidence = item
        xs = [float(point[0]) for point in box]
        ys = [float(point[1]) for point in box]
        scale = resolution / 72
        blocks.append({"text": text, "confidence": round(float(confidence), 4),
                       "bbox": [min(xs) / scale, min(ys) / scale, max(xs) / scale, max(ys) / scale]})
    return blocks


def ocr_quality(blocks: list[dict]) -> str:
    if not blocks:
        return "failed"
    mean_confidence = sum(float(block.get("confidence", 0)) for block in blocks) / len(blocks)
    return "ocr" if mean_confidence >= 0.55 else "low_confidence"


def _analyze_pdf(path: Path) -> tuple[list[str], list[dict], list[str]]:
    try:
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            if len(pdf.pages) > MAX_PDF_PAGES:
                raise PdfNoTextError(f"PDF exceeds the local processing limit of {MAX_PDF_PAGES} pages")
            pages_text: list[str] = []
            page_results: list[dict] = []
            warnings: list[str] = []
            for number, page in enumerate(pdf.pages, start=1):
                try:
                    words = page.extract_words(x_tolerance=2, y_tolerance=3, keep_blank_chars=False) or []
                    native = page.extract_text(layout=True) or ""
                    image_coverage = min(1.0, sum(max(0, image.get("width", 0) * image.get("height", 0)) for image in page.images) / max(1, page.width * page.height))
                    columns = _column_count(words, page.width)
                    classification = classify_page(
                        text=native, image_coverage=image_coverage, column_count=columns,
                        sparse_native_layer=not _has_body_text_layer(words, page.bbox),
                    )
                    ocr_blocks: list[dict] = []
                    if classification["strategy"] == "ocr":
                        ocr_blocks = _ocr_page(page)
                        classification["quality"] = ocr_quality(ocr_blocks)
                        if classification["quality"] == "failed":
                            warnings.append(f"Page {number}: OCR found no text; original page reference is retained")
                        elif classification["quality"] == "low_confidence":
                            warnings.append(f"Page {number}: OCR confidence is low; verify recognized text against the source")
                    elif classification["strategy"] == "text_with_ocr_regions":
                        for image in page.images:
                            image_bbox = (float(image["x0"]), float(image["top"]), float(image["x1"]), float(image["bottom"]))
                            image_area = max(0, image_bbox[2] - image_bbox[0]) * max(0, image_bbox[3] - image_bbox[1])
                            if image_area / max(1, page.width * page.height) < 0.03:
                                continue
                            # Native text must cover the body, not just a long
                            # footer or a header/footer pair over a scanned image.
                            if _has_body_text_layer(words, image_bbox):
                                continue
                            for ocr_block in _ocr_page(page, image_bbox):
                                ocr_block["bbox"] = [ocr_block["bbox"][0] + image_bbox[0], ocr_block["bbox"][1] + image_bbox[1], ocr_block["bbox"][2] + image_bbox[0], ocr_block["bbox"][3] + image_bbox[1]]
                                ocr_block["source"] = "ocr"
                                ocr_blocks.append(ocr_block)
                        if ocr_blocks:
                            classification["quality"] = "partial" if ocr_quality(ocr_blocks) == "ocr" else "low_confidence"
                            if classification["quality"] == "low_confidence":
                                warnings.append(f"Page {number}: mixed-page OCR confidence is low; verify recognized regions")
                        else:
                            warnings.append(f"Page {number}: mixed image/text content retained; no OCR region was selected")
                    if classification["quality"] in {"uncertain", "failed", "structure_uncertain"}:
                        warnings.append(f"Page {number}: parse quality {classification['quality']}; review the original page")
                    page_text = _merge_page_text(native, ocr_blocks)
                    tables = []
                    for table in page.extract_tables() or []:
                        rows = [[cell or "" for cell in row] for row in table]
                        if rows:
                            tables.append({"rows": len(rows), "columns": max(map(len, rows)), "data": rows, "quality": "structure_uncertain"})
                    page_results.append({"page_number": number, **classification, "native_text": native.strip(),
                                         "width": page.width, "height": page.height, "image_coverage": round(image_coverage, 4),
                                         "text_blocks": [{"text": word["text"], "bbox": [word["x0"], word["top"], word["x1"], word["bottom"]], "source": "native"} for word in words],
                                         "ocr_blocks": ocr_blocks, "tables": tables,
                                         "formula_recognition": "unverified_ocr" if ocr_blocks else "not_performed",
                                         "formula_candidates": [{"text": word["text"], "bbox": [word["x0"], word["top"], word["x1"], word["bottom"]], "status": "original_text_preserved"} for word in words if any(char in word["text"] for char in "=\u2211\u222b\u221a\u2264\u2265\u2248\u00d7\u00f7\u03b1\u03b2\u03b3\u03c0") ]})
                    pages_text.append(page_text)
                except PdfNoTextError:
                    raise
                except Exception as exc:
                    pages_text.append("")
                    page_results.append({"page_number": number, "page_type": "damaged", "strategy": "failed", "quality": "failed", "error": exc.__class__.__name__, "text_blocks": [], "ocr_blocks": [], "tables": []})
                    warnings.append(f"Page {number}: parsing failed ({exc.__class__.__name__}); page was not silently omitted")
            return pages_text, page_results, warnings
    except PdfNoTextError:
        raise
    except Exception as exc:
        raise PdfNoTextError(f"PDF cannot be opened or parsed: {exc.__class__.__name__}") from exc


def _render_page_snapshots(path: Path, page_count: int, warnings: list[str]) -> tuple[list[dict], dict[int, str]]:
    try:
        import pypdfium2 as pdfium
        from PIL import Image
    except ImportError:
        warnings.append("PDF page preview renderer is unavailable; original page images were not generated")
        return [], {}
    assets = []
    keys = {}
    total_bytes = 0
    try:
        document = pdfium.PdfDocument(str(path))
    except Exception as exc:
        warnings.append(f"Original PDF page previews are unavailable ({exc.__class__.__name__}); page text remains available")
        return [], {}
    try:
        for page_number in range(1, min(page_count, 300) + 1):
            try:
                page = document[page_number - 1]
                scale = min(1.4, 1400 / max(page.get_width(), page.get_height(), 1))
                image = page.render(scale=scale).to_pil().convert("RGB")
                image.thumbnail((1400, 1800), Image.Resampling.LANCZOS)
                buffer = io.BytesIO()
                image.save(buffer, format="JPEG", quality=78, optimize=True)
                data = buffer.getvalue()
                if total_bytes + len(data) > 30 * 1024 * 1024:
                    warnings.append("PDF page previews reached the 30 MB extraction limit; remaining originals are referenced by page number")
                    break
                total_bytes += len(data)
                key = f"pdf-page-{page_number}-{hashlib.sha256(data).hexdigest()[:12]}"
                keys[page_number] = key
                assets.append({"key": key, "data": data, "filename": f"pdf-page-{page_number}.jpg",
                               "caption": f"PDF page {page_number} preview; image content is not interpreted",
                               "locations": [{"page_number": page_number, "bbox": [0, 0, page.get_width(), page.get_height()]}]})
            except Exception as exc:
                warnings.append(f"Page {page_number}: original page preview failed ({exc.__class__.__name__})")
    finally:
        document.close()
    if page_count > 300:
        warnings.append("PDF page preview generation is limited to the first 300 pages")
    return assets, keys


def parse_pdf(path: Path, fallback_title: str) -> ParsedMaterial:
    pages, page_results, warnings = _analyze_pdf(path)
    joined = "\n".join(pages)
    clean_joined = clean_course_text(joined)
    has_confident_ocr = any(
        page.get("quality") == "ocr" and any(
            block.get("confidence", 0) >= 0.3 and clean_course_text(block.get("text", ""))
            for block in page.get("ocr_blocks", [])
        ) for page in page_results
    )
    if len(clean_joined.strip()) < MIN_TEXT_CHARS and not has_confident_ocr:
        raise PdfNoTextError("PDF contains no usable text; local OCR failed or the pages are blank")

    assets, page_image_keys = _render_page_snapshots(path, len(page_results), warnings)
    block_ids = {page["page_number"]: uuid.uuid4().hex for page in page_results}
    title, chapters, structure_warnings, structure_mode = build_pdf_structure(pages, page_results, block_ids, fallback_title)
    warnings.extend(structure_warnings)
    stats = {
        "chapters": len(chapters),
        "knowledgePoints": sum(len(chapter.points) for chapter in chapters),
        "codeBlocks": sum(chapter.code_count for chapter in chapters),
        "characters": len(joined),
        "pages": len(pages),
        "images": len(assets),
        "tables": sum(len(page.get("tables", [])) for page in page_results),
    }
    description = next((chapter.description for chapter in chapters if chapter.description), "")
    # Exact page membership was recorded while projecting text. Repeated headers,
    # identical pages and paragraphs continuing across pages cannot confuse it.
    owners: dict[str, list[tuple[int, int]]] = {}
    for chapter_index, chapter in enumerate(chapters):
        for point_index, point in enumerate(chapter.points):
            for block_id in point.source_block_ids:
                owners.setdefault(block_id, []).append((chapter_index, point_index))

    source_blocks = []
    for page_result in page_results:
        page_number = page_result["page_number"]
        block_id = block_ids[page_number]
        native_text = page_result.get("native_text", "")
        ocr_text = "\n".join(item["text"] for item in page_result.get("ocr_blocks", []))
        combined_text = "\n".join(value for value in (native_text, ocr_text) if value).strip()
        runs = []
        if native_text:
            runs.append({"text": native_text, "source": "native"})
        if ocr_text:
            runs.append({"text": ocr_text, "source": "ocr"})
        if page_number in page_image_keys:
            runs.append({"text": "", "image_key": page_image_keys[page_number]})
        membership = owners.get(block_id, [])
        chapter_index, point_index = membership[0] if membership else (0, 0)
        matching = chapters[chapter_index].points[point_index] if membership else None
        source_blocks.append({
            "id": block_id, "content_type": "paragraph", "content": {"text": combined_text, "runs": runs},
            "hierarchy": [], "source_location": {
                "page_number": page_number, "page_type": page_result.get("page_type"),
                "quality": page_result.get("quality"), "text_blocks": page_result.get("text_blocks", []),
                "ocr_blocks": page_result.get("ocr_blocks", []), "tables": page_result.get("tables", []),
                "formula_recognition": page_result.get("formula_recognition", "not_performed"),
            },
            "metadata": {"page": page_number, "chapter_index": chapter_index, "point_index": point_index,
                         "chapter_title": chapters[chapter_index].title if matching is not None else fallback_title,
                         "point_title": matching.title if matching is not None else fallback_title},
        })
    projection_structure = [{"title": chapter.title, "description": chapter.description,
                             "points": [{"title": point.title, "level": point.level, "content": list(point.content),
                                         "source_block_ids": list(point.source_block_ids),
                                         "code_blocks": [{"language": code.language, "lines": code.lines} for code in point.code_blocks]}
                                        for point in chapter.points]}
                            for chapter in chapters]
    source_document = {"schema_version": 1, "parser_version": "pdf-v2", "parser_revision": "scan-import-fix-1",
                       "document_id": uuid.uuid4().hex, "source_type": "pdf", "source_name": path.name, "title": title,
                       "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "warnings": warnings,
                       "structure_mode": structure_mode, "pages": page_results, "blocks": source_blocks,
                       "projection_structure": projection_structure}
    return ParsedMaterial(title, description, chapters, warnings, stats, source_document, assets)
