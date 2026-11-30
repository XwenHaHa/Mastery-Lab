"""Page-aware PDF parsing with local OCR and traceable source locations."""

from __future__ import annotations

import hashlib
import io
import re
import uuid
from difflib import SequenceMatcher
from pathlib import Path

from .md_parser import CodeBlock, ParsedChapter, ParsedMaterial, ParsedSection, _summarize

MIN_TEXT_CHARS = 20
MAX_PDF_PAGES = 300
MAX_HEADING_LEN = 42

CN_CHAPTER_RE = re.compile(r"^第\s*[一二三四五六七八九十百零〇\d]{1,4}\s*[章节篇部]\s*[、.:：]?\s*\S")
NUMBERED_RE = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})[\s、.]+\S")
UPPER_RE = re.compile(r"^[A-Z][A-Z0-9 \-_&/]{3,40}$")
CODE_LINE_RE = re.compile(r"^(?: {4,}|\t)\S")
SENTENCE_END = tuple("。！？；，、：:;,.!?")


class PdfNoTextError(RuntimeError):
    """PDF 没有可提取的文本层（多为扫描件）。"""


def _looks_like_heading(line: str) -> tuple[bool, int]:
    text = line.strip()
    if not text or len(text) > MAX_HEADING_LEN:
        return False, 0
    if text.endswith(SENTENCE_END):
        return False, 0
    if CN_CHAPTER_RE.match(text):
        return True, 1
    numbered = NUMBERED_RE.match(text)
    if numbered:
        depth = numbered.group(1).count(".") + 1
        return True, min(depth, 2)
    if UPPER_RE.match(text) and any(ch.isalpha() for ch in text):
        return True, 1
    return False, 0


def _collect_code(lines: list[str], sink: list[str], blocks: list[CodeBlock]) -> None:
    """把缩进文本行收成代码块，其余行原样写入 sink。

    注意：非代码行必须无条件写入 sink，早期版本只在「刚关闭一个代码块」时才写，
    导致 PDF 正文在有代码块的段落里被静默丢弃。
    """

    buffer: list[str] = []

    def flush() -> None:
        nonlocal buffer
        if not buffer:
            return
        sink.extend(["```text", *buffer, "```"])
        blocks.append(CodeBlock(language="text", lines=len(buffer)))
        buffer = []

    for line in lines:
        if CODE_LINE_RE.match(line):
            buffer.append(line)
            continue
        flush()
        sink.append(line)
    flush()


def classify_page(*, text: str, image_coverage: float, column_count: int = 1) -> dict:
    clean_text = (text or "").strip()
    if column_count > 1 and len(clean_text) >= MIN_TEXT_CHARS:
        return {"page_type": "complex_layout", "strategy": "layout_text", "quality": "structure_uncertain"}
    if not clean_text and image_coverage >= 0.55:
        return {"page_type": "scanned_image", "strategy": "ocr", "quality": "ocr_pending"}
    if clean_text and image_coverage >= 0.2:
        return {"page_type": "mixed", "strategy": "text_with_ocr_regions", "quality": "partial"}
    if len(clean_text) >= MIN_TEXT_CHARS:
        return {"page_type": "native_text", "strategy": "text", "quality": "normal"}
    if not clean_text and image_coverage == 0:
        return {"page_type": "empty", "strategy": "none", "quality": "failed"}
    return {"page_type": "uncertain", "strategy": "review", "quality": "uncertain"}


def _column_count(words: list[dict], page_width: float) -> int:
    centers = sorted((float(word["x0"]) + float(word["x1"])) / 2 for word in words)
    if len(centers) < 12:
        return 1
    gaps = [(centers[index + 1] - centers[index], index) for index in range(len(centers) - 1)]
    gap, split = max(gaps, default=(0.0, 0))
    return 2 if gap > page_width * 0.16 and split > len(centers) * 0.2 and split < len(centers) * 0.8 else 1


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
                    classification = classify_page(text=native, image_coverage=image_coverage, column_count=columns)
                    ocr_blocks: list[dict] = []
                    if classification["strategy"] == "ocr":
                        ocr_blocks = _ocr_page(page)
                        classification["quality"] = ocr_quality(ocr_blocks)
                        if classification["quality"] == "failed":
                            warnings.append(f"Page {number}: OCR found no text; original page reference is retained")
                        elif classification["quality"] == "low_confidence":
                            warnings.append(f"Page {number}: OCR confidence is low; verify recognized text against the source")
                    elif classification["strategy"] == "text_with_ocr_regions":
                        native_boxes = [(float(word["x0"]), float(word["top"]), float(word["x1"]), float(word["bottom"])) for word in words]
                        for image in page.images:
                            image_bbox = (float(image["x0"]), float(image["top"]), float(image["x1"]), float(image["bottom"]))
                            image_area = max(0, image_bbox[2] - image_bbox[0]) * max(0, image_bbox[3] - image_bbox[1])
                            if image_area / max(1, page.width * page.height) < 0.03:
                                continue
                            if any(min(box[2], image_bbox[2]) > max(box[0], image_bbox[0]) and min(box[3], image_bbox[3]) > max(box[1], image_bbox[1]) for box in native_boxes):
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
                    page_text = native.strip()
                    if ocr_blocks:
                        ocr_text = "\n".join(item["text"] for item in ocr_blocks)
                        page_text = (page_text + "\n" + ocr_text).strip()
                    tables = []
                    for table in page.extract_tables() or []:
                        rows = [[cell or "" for cell in row] for row in table]
                        if rows:
                            tables.append({"rows": len(rows), "columns": max(map(len, rows)), "data": rows, "quality": "structure_uncertain"})
                    page_results.append({"page_number": number, **classification, "native_text": native.strip(),
                                         "width": page.width, "height": page.height, "image_coverage": round(image_coverage, 4),
                                         "text_blocks": [{"text": word["text"], "bbox": [word["x0"], word["top"], word["x1"], word["bottom"]], "source": "native"} for word in words],
                                         "ocr_blocks": ocr_blocks, "tables": tables,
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
    pages, page_results, parse_warnings = _analyze_pdf(path)
    assets, page_image_keys = _render_page_snapshots(path, len(page_results), parse_warnings)
    joined = "\n".join(pages)
    has_confident_ocr = any(
        page.get("quality") == "ocr" and any(block.get("confidence", 0) >= 0.3 for block in page.get("ocr_blocks", []))
        for page in page_results
    )
    if len(joined.strip()) < MIN_TEXT_CHARS and not has_confident_ocr:
        raise PdfNoTextError("PDF contains no usable text; local OCR failed or the pages are blank")

    chapters: list[ParsedChapter] = []
    current_chapter: ParsedChapter | None = None
    current_point: ParsedSection | None = None
    chapter_body: list[str] = []
    point_lines: list[str] = []
    title = ""
    saw_heading = False
    took_first_line = False
    empty_pages = 0

    def flush_point() -> None:
        nonlocal current_point, point_lines
        if current_point is not None and current_chapter is not None:
            # 缩进代码的识别要拿到整段行，逐行判断永远凑不成一个代码块
            _collect_code(point_lines, current_point.content, current_point.code_blocks)
            current_chapter.points.append(current_point)
        current_point = None
        point_lines = []

    def flush_chapter() -> None:
        nonlocal current_chapter, chapter_body
        if current_chapter is not None:
            current_chapter.description = _summarize(chapter_body)
            chapters.append(current_chapter)
        current_chapter = None
        chapter_body = []

    for page_index, page_text in enumerate(pages, start=1):
        lines = [line for line in page_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
        if not page_text.strip():
            empty_pages += 1

        for raw in lines:
            line = raw.strip()
            if not line:
                if current_point is not None:
                    point_lines.append("")
                elif current_chapter is not None:
                    chapter_body.append("")
                continue

            is_heading, depth = _looks_like_heading(line)
            if is_heading:
                saw_heading = True
                if depth == 1 and not title and not chapters and current_chapter is None:
                    title = line
                    continue
                if depth == 1:
                    flush_point()
                    flush_chapter()
                    current_chapter = ParsedChapter(title=line, description="", points=[])
                else:
                    flush_point()
                    if current_chapter is None:
                        current_chapter = ParsedChapter(title=f"第 {page_index} 页", description="", points=[])
                    current_point = ParsedSection(title=line, level=3)
                continue

            # 首页第一行通常就是书名：没有识别到标题层级时用它做课程名，
            # 而不是让课程名退化成"第 1 页"
            if not took_first_line and page_index == 1 and not title and not chapters and current_chapter is None:
                took_first_line = True
                if len(line) <= 80:
                    title = line
                    continue

            if current_point is not None:
                point_lines.append(raw)
            elif current_chapter is not None:
                chapter_body.append(raw)
            else:
                # 章节之前的内容：单独开一章承载，避免丢内容
                current_chapter = ParsedChapter(title=f"开篇（第 {page_index} 页）", description="", points=[])
                chapter_body.append(raw)
    flush_point()
    flush_chapter()

    # 完全识别不到标题：按页组织，明确告知
    if not saw_heading:
        chapters = []
        for page_index, page_text in enumerate(pages, start=1):
            if not page_text.strip():
                continue
            point = ParsedSection(title=f"第 {page_index} 页", level=3)
            _collect_code([line.rstrip() for line in page_text.split("\n")], point.content, point.code_blocks)
            chapters.append(
                ParsedChapter(
                    title=f"第 {page_index} 页",
                    description=_summarize([line.rstrip() for line in page_text.split("\n")]),
                    points=[point],
                )
            )

    if not chapters:
        raise PdfNoTextError("PDF 有文本层但内容为空，无法生成课程结构")

    for chapter in chapters:
        if not chapter.points:
            filler = ParsedSection(title=chapter.title, level=3)
            filler.content = []
            chapter.points.append(filler)

    warnings: list[str] = list(parse_warnings)
    if not saw_heading:
        warnings.append("未识别到 PDF 标题层级，已按页生成章节与知识点")
    if empty_pages:
        warnings.append(f"有 {empty_pages} 页没有文字（可能是插图页），已跳过")
    if not title:
        title = chapters[0].title if chapters else fallback_title
        if title.startswith("第 ") and title.endswith(" 页"):
            title = fallback_title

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
    source_blocks = []
    for page_result in page_results:
        page_number = page_result["page_number"]
        block_id = uuid.uuid4().hex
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
        text = pages[page_number - 1].strip() if page_number <= len(pages) else ""
        normalized_page = re.sub(r"\s+", " ", text.casefold()).strip()
        page_tokens = set(re.findall(r"\w+", normalized_page))
        common_words = {"a", "an", "the", "and", "or", "but", "with", "from", "for", "to", "of", "in", "on", "is", "are", "was", "were", "be", "this", "that", "these", "those", "it", "as", "by", "at", "into", "using", "text", "code", "example", "multiple", "words"}
        candidates = []
        for chapter_index, chapter in enumerate(chapters):
            for point_index, point in enumerate(chapter.points):
                point_text = re.sub(r"\s+", " ", point.text.casefold()).strip()
                if not point_text:
                    continue
                if point_text in normalized_page:
                    score = 1.0
                else:
                    point_tokens = set(re.findall(r"\w+", point_text)) - common_words
                    shared_tokens = page_tokens & point_tokens
                    overlap = len(shared_tokens) / max(1, len(point_tokens))
                    ratio = SequenceMatcher(None, normalized_page, point_text).ratio()
                    score = 1.0 if len(shared_tokens) >= 2 and overlap >= 0.45 else (ratio if ratio >= 0.8 else 0)
                if score >= 0.8:
                    candidates.append((score, chapter_index, point_index, point))
        if not candidates and chapters:
            candidates = [(0, min(page_number - 1, len(chapters) - 1), 0, chapters[min(page_number - 1, len(chapters) - 1)].points[0])]
        for _, chapter_index, point_index, point in candidates:
            point.source_block_ids.append(block_id)
        primary = max(candidates, key=lambda item: item[0]) if candidates else None
        chapter_index, point_index, matching = (primary[1], primary[2], primary[3]) if primary else (0, 0, None)
        source_blocks.append({"id": block_id, "content_type": "paragraph", "content": {"text": combined_text, "runs": runs},
                              "hierarchy": [], "source_location": {"page_number": page_number, "page_type": page_result.get("page_type"), "quality": page_result.get("quality"), "text_blocks": page_result.get("text_blocks", []), "ocr_blocks": page_result.get("ocr_blocks", []), "tables": page_result.get("tables", [])},
                              "metadata": {"page": page_number, "chapter_index": chapter_index, "point_index": point_index,
                                           "chapter_title": chapters[chapter_index].title if matching is not None else fallback_title,
                                           "point_title": matching.title if matching is not None else fallback_title}})
    projection_structure = [{"title": chapter.title, "description": chapter.description,
                             "points": [{"title": point.title, "level": point.level, "content": list(point.content),
                                         "source_block_ids": list(point.source_block_ids),
                                         "code_blocks": [{"language": code.language, "lines": code.lines} for code in point.code_blocks]}
                                        for point in chapter.points]}
                            for chapter in chapters]
    source_document = {"schema_version": 1, "parser_version": "pdf-v2", "document_id": uuid.uuid4().hex,
                       "source_type": "pdf", "source_name": path.name, "title": title,
                       "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "warnings": warnings,
                       "pages": page_results, "blocks": source_blocks, "projection_structure": projection_structure}
    return ParsedMaterial(title=title, description=description, chapters=chapters, warnings=warnings, stats=stats, source_document=source_document, assets=assets)
