"""Source-document projection and querying, independent of the teaching engine."""
from __future__ import annotations

import json
import re
from copy import deepcopy

from .md_parser import CodeBlock, ParsedChapter, ParsedMaterial, ParsedSection


def walk_blocks(blocks):
    for block in blocks:
        yield block
        for cell in block['content'].get('cells', []):
            yield from walk_blocks(cell['blocks'])


def markdown_text(text: str) -> str:
    # The small frontend renderer does not implement Markdown backslash escapes.
    # Neutralize author-supplied syntax; retain exact original text in source runs.
    return re.sub(r'[\[\]`*_!|~$]', lambda m: chr(ord(m[0]) + 0xFEE0), text)


def block_text(block: dict) -> str:
    content = block['content']
    if block['content_type'] == 'table':
        # A Markdown grid cannot preserve pipes/newlines/nested tables faithfully.
        # Keep cell coordinates and verbatim child content for the teaching engine;
        # the immutable source preview renders the actual grid and merged spans.
        rows = [f"[表格：{content['rows']} 行 × {content['columns']} 列]"]
        for cell in content['cells']:
            value = '\n'.join(block_text(b) for b in cell['blocks'])
            rows.append(f"[行 {cell['row']}，列 {cell['column']}；跨 {cell['row_span']} 行 × {cell['col_span']} 列]\n{value}")
        return '\n\n'.join(rows)
    pieces = []
    for run in content.get('runs', []):
        if run.get('image_key') or run.get('material_id'):
            label = markdown_text(run.get('text') or '教材图片（未进行图像识别）').replace('(', '（').replace(')', '）')
            if run.get('material_id'):
                pieces.append(f"\n![{label}](material://{run['material_id']})\n")
            else:
                pieces.append(f"\n[图片引用 {run['image_key']}；未进行图像识别]\n")
        else:
            text = run.get('text', '')  # Preserve technical syntax for teaching/code, not full-width lookalikes.
            if run.get('bold'): text = f'**{text}**'
            if run.get('italic'): text = f'*{text}*'
            pieces.append(text)
    text = ''.join(pieces) if 'runs' in content else content.get('text', '')
    if block['content_type'] == 'heading':
        return '#' * min(6, block['metadata'].get('heading_level', 1)) + ' ' + text
    if block['content_type'] == 'list_item':
        listing = block['metadata']['list']
        prefix = (str(listing.get('number', '•')) + '. ') if listing['ordered'] else '- '
        return '  ' * min(listing['level'], 8) + prefix + text
    return text


def _project_pptx(source: dict, assets: list[dict], fallback_title: str) -> ParsedMaterial:
    blocks = source['blocks']
    title = next((b['content'].get('title') for b in blocks if b['content'].get('title')), fallback_title)
    chapter = ParsedChapter(title or fallback_title, '', [])
    meaningful = False
    character_count = 0
    table_count = 0
    for block in blocks:
        content = block['content']
        number = int(content['slide_number'])
        heading = content.get('title') or f'第 {number} 张幻灯片'
        meaningful = meaningful or bool(content.get('title', '').strip())
        lines = [f'幻灯片 {number}', f'标题：{heading}']
        for item in content.get('text_blocks', []):
            text = item.get('text', '').strip()
            if text and item.get('role') != 'title':
                lines.extend(['', f"{'正文' if item.get('role') == 'text' else '文本'}：{text}"])
                meaningful = True
        for table_index, table in enumerate(content.get('tables', []), 1):
            table_count += 1
            lines.extend(['', f"[表格 {table_index}：{table['rows']} 行 × {table['columns']} 列]"])
            for cell in table.get('cells', []):
                value = cell.get('text', '')
                lines.append(f"[行 {cell['row'] + 1}，列 {cell['column'] + 1}；跨 {cell.get('row_span', 1)} 行 × {cell.get('col_span', 1)} 列] {value}")
                meaningful = meaningful or bool(value.strip())
        for image in content.get('images', []):
            label = markdown_text(image.get('alt_text') or image.get('name') or '教材图片')
            if image.get('material_id'):
                lines.extend(['', f"![{label}](material://{image['material_id']})", f'[幻灯片 {number}；图片素材未进行图像识别]'])
            else:
                lines.extend(['', f'[图片：{label}；未进行图像识别]'])
            meaningful = True
        notes = content.get('speaker_notes', '').strip()
        if notes:
            lines.extend(['', '[演讲者备注]', notes])
            meaningful = True
        character_count += sum(map(len, lines))
        chapter.points.append(ParsedSection(heading, 2, content=lines, source_block_ids=[block['id']]))
    if not meaningful:
        from .pptx_package import PptxParseError
        raise PptxParseError('PPTX 没有可解析的文本、表格内容、备注或图片，未生成课程')
    chapter.description = next((b['content'].get('title', '') for b in blocks if b['content'].get('title')), '')[:120]
    return ParsedMaterial(title or fallback_title, chapter.description, [chapter], source['warnings'],
                          {'chapters': 1, 'knowledgePoints': len(chapter.points), 'codeBlocks': 0,
                           'characters': character_count, 'sourceBlocks': len(blocks), 'images': len(assets),
                           'tables': table_count}, source, assets)


def _project_pdf(source: dict, fallback_title: str) -> ParsedMaterial:
    structure = source.get('projection_structure')
    if not structure:
        from .docx_package import DocxParseError
        raise DocxParseError('PDF source projection structure is missing')
    chapters = []
    for chapter_data in structure:
        points = []
        for point_data in chapter_data['points']:
            code_blocks = [CodeBlock(language=item['language'], lines=item['lines']) for item in point_data.get('code_blocks', [])]
            points.append(ParsedSection(point_data['title'], point_data['level'], content=list(point_data['content']),
                                        code_blocks=code_blocks, source_block_ids=list(point_data['source_block_ids'])))
        chapters.append(ParsedChapter(chapter_data['title'], chapter_data['description'], points))
    return ParsedMaterial(source.get('title') or fallback_title, '', chapters, source.get('warnings', []),
                          {'chapters': len(chapters), 'knowledgePoints': sum(len(chapter.points) for chapter in chapters),
                           'codeBlocks': sum(chapter.code_count for chapter in chapters),
                           'characters': sum(len(point.text) for chapter in chapters for point in chapter.points),
                           'pages': len(source.get('pages', [])), 'sourceBlocks': len(source['blocks'])}, source, [])


def project_document(source: dict, assets: list[dict], fallback_title: str) -> ParsedMaterial:
    if source.get('parser_version') == 'pdf-v2':
        return _project_pdf(source, fallback_title)
    if source.get('parser_version') == 'pptx-v1':
        return _project_pptx(source, assets, fallback_title)
    blocks = source['blocks']
    title = next((b['content']['text'] for b in blocks if b['metadata'].get('is_title') and b['content'].get('text')), fallback_title)
    chapters: list[ParsedChapter] = []
    chapter = None
    point = None
    meaningful = any(any((r.get('text', '').strip() and not r.get('generated'))
                             or r.get('image_key') or r.get('material_id')
                             for r in b['content'].get('runs', [])) for b in walk_blocks(blocks))
    for block in blocks:
        level = block['metadata'].get('heading_level', 0)
        if level == 1 and not block['metadata'].get('is_title'):
            chapter = ParsedChapter(block['content']['text'] or '未命名章节', '', [])
            chapters.append(chapter)
            point = None
        if chapter is None:
            chapter = ParsedChapter('开篇' if any(b['metadata'].get('heading_level') for b in blocks) else '全文', '', [])
            chapters.append(chapter)
        if level >= 2 or point is None:
            point = ParsedSection(block['content'].get('text') if level >= 2 else chapter.title, level or 3)
            chapter.points.append(point)
        point.source_block_ids.append(block['id'])
        point.content.append(block_text(block))
        if not chapter.description and block['content_type'] == 'paragraph':
            chapter.description = block['content'].get('text', '')[:120]
    if not meaningful:
        from .docx_package import DocxParseError
        raise DocxParseError('DOCX 没有可解析的正文或图片，未生成课程')
    return ParsedMaterial(title, next((c.description for c in chapters if c.description), ''), chapters,
                          source['warnings'], {'chapters': len(chapters), 'knowledgePoints': sum(len(c.points) for c in chapters),
                          'codeBlocks': 0, 'characters': sum(len(p.text) for c in chapters for p in c.points),
                          'sourceBlocks': len(blocks), 'images': len(assets),
                          'tables': sum(b['content_type'] == 'table' for b in walk_blocks(blocks))}, source, assets)


def source_snapshot(course) -> dict | None:
    try:
        source = json.loads(course.parse_meta or '{}').get('source_document')
        return source if isinstance(source, dict) and source.get('schema_version') == 1 else None
    except (ValueError, AttributeError):
        return None


def remove_point_sources(course, ids: list[int]) -> None:
    """Mutate the snapshot; persistence callers must lock then refresh parse_meta."""
    meta = json.loads(course.parse_meta or '{}')
    source = meta.get('source_document')
    if isinstance(source, dict):
        for point_id in ids:
            source.get('point_sources', {}).pop(str(point_id), None)
        course.parse_meta = json.dumps(meta, ensure_ascii=False)


def source_context(course, point) -> str:
    source = source_snapshot(course)
    if not source:
        return ''
    ids = set(source.get('point_sources', {}).get(str(point.id), []))
    if not ids:
        return ''
    from .pdf_pages import point_blocks
    locations = [b['source_location'] for b in point_blocks(course, point, included_only=True)]
    references = []
    for location in locations[:20]:
        if 'page_number' in location:
            references.append(f"PDF page {location['page_number']} ({location.get('quality', 'unknown')})")
        elif 'slide_number' in location:
            references.append(f"\u5e7b\u706f\u7247 {location['slide_number']}")
        elif location.get('part') == 'web':
            original_url = source.get('original_url', '')
            final_url = location.get('url', source.get('final_url', original_url))
            reference = f"Web page {original_url}"
            if final_url and final_url != original_url:
                reference += f" (redirected to {final_url})"
            references.append(reference)
        elif 'paragraph_index' in location:
            references.append(f"{location['part']} paragraph {location['paragraph_index']}")
        else:
            references.append(f"{location.get('part', 'Source')} table {location.get('table_index', '?')}")
    pdf_quality_warning = any(location.get('quality') not in {'normal', 'ocr'} for location in locations)
    unverified_ocr = any(location.get('formula_recognition') == 'unverified_ocr' for location in locations)
    return ('\n[教材来源] ' + source['source_name'] + '\n' + '；'.join(dict.fromkeys(references))
            + '\n来源快照供追溯；当前教学以用户当前知识点正文为准。原始提取层中的图片仅有引用与描述；若没有下方单独标注的原页视觉分析，则未进行图像识别。不可声称当前教师直接看到了图片细节。'
            + ('\nOCR 中的公式、上下标及图表关系未经验证；解释或推导前须对照原页核对，无法核对时明确说明不确定，不可猜补缺失符号。' if unverified_ocr else '')
            + ('\n文档有未完全解析的内容，不能将其作为已读取事实。' if source['warnings'] or pdf_quality_warning else ''))


def preview_source(course, point_id: int | None, offset: int, limit: int, *, page_number: int | None = None, teaching_only: bool = False) -> dict:
    source = source_snapshot(course)
    if source is None:
        return {'available': False, 'documentId': '', 'sourceName': course.source_name,
                'sourceType': course.source_type, 'total': 0, 'offset': offset, 'limit': limit, 'blocks': [], 'warnings': []}
    blocks = source['blocks']
    if point_id is not None:
        ids = set(source.get('point_sources', {}).get(str(point_id), []))
        blocks = [b for b in blocks if b['id'] in ids]
    if page_number is not None:
        blocks = [b for b in blocks if b.get('source_location', {}).get('page_number') == page_number]
    if teaching_only:
        from .pdf_pages import excluded_pages
        excluded = excluded_pages(course)
        blocks = [b for b in blocks if b.get('source_location', {}).get('page_number') not in excluded]
    return {'available': True, 'documentId': source['document_id'], 'sourceName': source['source_name'],
            'sourceType': source['source_type'], 'total': len(blocks), 'offset': offset, 'limit': limit,
            'blocks': deepcopy(blocks[offset:offset + limit]), 'warnings': source['warnings'],
            'originalUrl': source.get('original_url', ''), 'finalUrl': source.get('final_url', ''),
            'fetchedAt': source.get('fetched_at', ''), 'pageTitle': source.get('source_name', '')}
