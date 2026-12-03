"""Conservative PDF-to-course projection, separate from text/OCR extraction.

Raw source layers are not changed here. OCR and uncertain layouts stay page-based;
source references are assigned from actual page positions, never text similarity.
"""
from __future__ import annotations

import re

from .md_parser import CodeBlock, ParsedChapter, ParsedSection, _summarize

MAX_HEADING_LEN = 42
CN_CHAPTER_RE = re.compile(r"^第\s*[一二三四五六七八九十百零〇\d]{1,4}\s*[章节篇部讲]\s*[、.:：]?\s*\S")
NUMBERED_RE = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})(?:[\s、]+|\.(?=\s))\s*(.+)$")
CODE_LINE_RE = re.compile(r"^(?: {4,}|\t)\S")
SENTENCE_END = tuple("。！？；，、：:;,.!?")


def _is_watermark_line(line: str) -> bool:
    compact = re.sub(r"\s+", "", line)
    # Deliberately narrow: do not remove ordinary prose about public accounts.
    return len(compact) <= 160 and (
        compact in {"免费分享", "扫码领课"}
        or (compact.startswith(("公众号：", "公众号:")) and "免费分享" in compact)
    )


def clean_course_text(text: str) -> str:
    """Drop only explicit promotional watermark lines; retain indentation/content."""
    return "\n".join(line for line in text.splitlines() if not _is_watermark_line(line)).strip()


def _looks_like_heading(line: str) -> tuple[bool, int]:
    text = line.strip()
    if not text or len(text) > MAX_HEADING_LEN or _is_watermark_line(text):
        return False, 0
    if text.endswith(SENTENCE_END) or text.upper().startswith("ISBN"):
        return False, 0
    if CN_CHAPTER_RE.match(text):
        return True, 1
    numbered = NUMBERED_RE.match(text)
    if numbered:
        label = numbered.group(2)
        if re.search(r"[=+*/^<>∑∫√≤≥≈×÷]|\b[A-Za-z]\s*[\[(]", label):
            return False, 0
        if re.search(r"[\u3400-\u9fff]|[A-Za-z]{2,}", label):
            return True, min(numbered.group(1).count(".") + 1, 2)
    # Capitalization alone is not evidence of a chapter (publisher/logo/ISBN).
    return False, 0


def _collect_code(lines: list[str], sink: list[str], blocks: list[CodeBlock]) -> None:
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            sink.extend(["```text", *buffer, "```"])
            blocks.append(CodeBlock(language="text", lines=len(buffer)))
            buffer.clear()

    for line in lines:
        if CODE_LINE_RE.match(line):
            buffer.append(line)
        else:
            flush()
            sink.append(line)
    flush()


def build_pdf_structure(
    pages: list[str], page_results: list[dict], block_ids: dict[int, str], fallback_title: str,
) -> tuple[str, list[ParsedChapter], list[str], str]:
    warnings: list[str] = []
    clean_pages = [clean_course_text(text) for text in pages]
    has_ocr = any(page.get("strategy") == "ocr" or page.get("ocr_blocks") for page in page_results)
    uncertain = has_ocr or any(
        page.get("page_type") in {"complex_layout", "damaged", "empty", "uncertain"}
        or page.get("quality") in {"failed", "low_confidence", "uncertain", "structure_uncertain"}
        for page in page_results
    ) or any(not text for text in clean_pages)
    if any(_is_watermark_line(line) for text in pages for line in text.splitlines()):
        warnings.append("已从课程正文中过滤明确的分享水印；原始识别文本仍保留在来源快照中。")
    if has_ocr:
        warnings.append("本 PDF 使用普通 OCR：公式、上下标、图表及阅读顺序未经验证，请对照原页核对，不能将识别文字视为准确公式。")
    empty_pages = sum(not text for text in clean_pages)
    if empty_pages:
        warnings.append(f"有 {empty_pages} 页未提取到可用正文，已保留原页引用供核对。")

    chapters: list[ParsedChapter] = []
    title = ""
    chapter: ParsedChapter | None = None
    point: ParsedSection | None = None
    chapter_body: list[str] = []
    point_lines: list[str] = []
    chapter_pages: set[int] = set()
    body_pages: set[int] = set()
    point_pages: set[int] = set()
    saw_heading = False

    def references(numbers: set[int]) -> list[str]:
        return [block_ids[number] for number in sorted(numbers)]

    def flush_point() -> None:
        nonlocal point, point_lines, point_pages
        if point is not None and chapter is not None:
            _collect_code(point_lines, point.content, point.code_blocks)
            point.source_block_ids = references(point_pages)
            chapter.points.append(point)
        point, point_lines, point_pages = None, [], set()

    def flush_chapter() -> None:
        nonlocal chapter, chapter_body, chapter_pages, body_pages
        if chapter is not None:
            chapter.description = _summarize(chapter_body)
            # Chapter-level prose is real content, not just a 120-character summary.
            if any(line.strip() for line in chapter_body):
                intro = ParsedSection(title=chapter.title, level=3, source_block_ids=references(body_pages | chapter_pages))
                _collect_code(chapter_body, intro.content, intro.code_blocks)
                chapter.points.insert(0, intro)
            elif chapter.points:
                # The chapter heading may live on an earlier page with no prose.
                first = chapter.points[0]
                first.source_block_ids = list(dict.fromkeys(references(chapter_pages) + first.source_block_ids))
            if not chapter.points:
                chapter.points.append(ParsedSection(title=chapter.title, level=3, source_block_ids=references(chapter_pages)))
            chapters.append(chapter)
        chapter, chapter_body, chapter_pages, body_pages = None, [], set(), set()

    if not uncertain:
        for number, text in enumerate(clean_pages, 1):
            for raw in text.splitlines():
                line = raw.strip()
                if not line:
                    if point is not None:
                        point_lines.append("")
                    elif chapter is not None:
                        chapter_body.append("")
                    continue
                heading, depth = _looks_like_heading(line)
                if heading:
                    saw_heading = True
                    flush_point()
                    if depth == 1:
                        flush_chapter()
                        chapter = ParsedChapter(title=line, description="", points=[])
                        chapter_pages = {number}
                    else:
                        if chapter is None:
                            chapter = ParsedChapter(title=f"第 {number} 页", description="", points=[])
                        point = ParsedSection(title=line, level=3)
                        point_pages = {number}
                    continue
                if not title and number == 1 and chapter is None and not chapters and len(line) <= 80:
                    title = line
                    continue
                if point is not None:
                    point_lines.append(raw)
                    point_pages.add(number)
                else:
                    if chapter is None:
                        chapter = ParsedChapter(title=f"开篇（第 {number} 页）", description="", points=[])
                    chapter_body.append(raw)
                    body_pages.add(number)
        flush_point()
        flush_chapter()

    if uncertain or not saw_heading:
        chapters = []
        for number, text in enumerate(clean_pages, 1):
            page_point = ParsedSection(title=f"第 {number} 页", level=3, source_block_ids=[block_ids[number]])
            if page_results[number - 1].get("strategy") == "ocr" or page_results[number - 1].get("ocr_blocks"):
                # OCR whitespace/layout is not evidence of program source code.
                page_point.content = text.splitlines()
            else:
                _collect_code(text.splitlines(), page_point.content, page_point.code_blocks)
            chapters.append(ParsedChapter(title=page_point.title, description=_summarize(text.splitlines()), points=[page_point]))
        reason = "扫描识别或页面版式的标题层级不可靠" if uncertain else "未识别到可靠的 PDF 标题层级"
        warnings.append(f"{reason}，已按页保留正文生成章节与知识点，请核对后调整结构。")
        return fallback_title, chapters, warnings, "pages"
    return title or fallback_title, chapters, warnings, "headings"