"""Deterministic PowerPoint OOXML extraction without launching Office."""
from __future__ import annotations

import hashlib
from struct import unpack_from
from zlib import crc32
from pathlib import Path

from lxml import etree

from ..core.config import settings
from .md_parser import ParsedChapter, ParsedMaterial, ParsedSection, _summarize
from .pptx_package import PptxPackage, PptxParseError, read_package

P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
NS = {'p': P, 'a': A, 'r': R}


def _text(paragraph) -> str:
    chunks = []
    for child in paragraph.iter():
        if child.tag == f'{{{A}}}t' and child.text:
            chunks.append(child.text)
        elif child.tag == f'{{{A}}}br':
            chunks.append('\n')
    return ''.join(chunks)


def _shape_position(shape) -> dict | None:
    xfrm = shape.find('./p:spPr/a:xfrm', NS)
    if xfrm is None:
        xfrm = shape.find('./p:xfrm', NS)
    if xfrm is None:
        return None
    off = xfrm.find('./a:off', NS)
    ext = xfrm.find('./a:ext', NS)
    if off is None or ext is None:
        return None
    try:
        return {key: int(value) for key, value in (
            ('x', off.get('x', '0')), ('y', off.get('y', '0')),
            ('cx', ext.get('cx', '0')), ('cy', ext.get('cy', '0')))}
    except ValueError:
        return None


def _paragraphs(shape) -> list[str]:
    return [text for para in shape.findall('.//a:p', NS) if (text := _text(para)).strip()]


def _shape_name(shape) -> tuple[str, str]:
    node = shape.find('./p:nvSpPr/p:cNvPr', NS)
    if node is None:
        node = shape.find('./p:nvGraphicFramePr/p:cNvPr', NS)
    if node is None:
        node = shape.find('./p:nvPicPr/p:cNvPr', NS)
    name = node.get('name', '') if node is not None else ''
    descr = node.get('descr', '') if node is not None else ''
    return name, descr


def _table(shape, remaining_cells: int) -> dict:
    tbl = shape.find('.//a:tbl', NS)
    rows = tbl.findall('./a:tr', NS) if tbl is not None else []
    grid = tbl.find('./a:tblGrid', NS) if tbl is not None else None
    grid_rows = [row.findall('./a:tc', NS) for row in rows]
    columns = max(len(grid) if grid is not None else 0, max(map(len, grid_rows), default=0))
    if len(rows) * columns > remaining_cells:
        raise PptxParseError('PPTX 表格网格单元总数超过上限')
    cells = []
    for row_index, row_cells in enumerate(grid_rows):
        for col_index, cell in enumerate(row_cells):
            props = cell.find('./a:tcPr', NS)
            try:
                row_span = int(cell.get('rowSpan', props.get('rowSpan', '1') if props is not None else '1'))
                col_span = int(cell.get('gridSpan', props.get('gridSpan', '1') if props is not None else '1'))
            except ValueError as exc:
                raise PptxParseError('PPTX 表格包含无效的合并单元格范围') from exc
            if not (1 <= row_span <= len(rows) - row_index and 1 <= col_span <= columns - col_index):
                raise PptxParseError('PPTX 表格包含超出网格的合并单元格范围')
            cells.append({
                'row': row_index, 'column': col_index,
                'row_span': row_span, 'col_span': col_span,
                'h_merge': cell.get('hMerge') in {'1', 'true'} or (props is not None and props.get('hMerge') in {'1', 'true'}),
                'v_merge': cell.get('vMerge') in {'1', 'true'} or (props is not None and props.get('vMerge') in {'1', 'true'}),
                'text': '\n'.join(_paragraphs(cell)),
            })
    return {'rows': len(rows), 'columns': columns, 'cells': cells}


def _valid_png(data: bytes) -> bool:
    # Check the container and chunk integrity without decompressing pixel data.
    offset = 8
    has_pixels = False
    view = memoryview(data)
    while offset + 12 <= len(data):
        size, kind = unpack_from('>I4s', data, offset)
        end = offset + 8 + size
        if end + 4 > len(data) or crc32(view[offset + 4:end]) != unpack_from('>I', data, end)[0]:
            return False
        if offset == 8:
            if kind != b'IHDR' or size != 13 or not all(unpack_from('>II', data, offset + 8)):
                return False
        if kind == b'IDAT':
            has_pixels = True
        if kind == b'IEND':
            return size == 0 and has_pixels and end + 4 == len(data)
        offset = end + 4
    return False


def _image_type(data: bytes) -> tuple[str, str] | None:
    signatures = ((b'\x89PNG\r\n\x1a\n', 'image/png', '.png'),
                  (b'\xff\xd8\xff', 'image/jpeg', '.jpg'),
                  (b'GIF87a', 'image/gif', '.gif'), (b'GIF89a', 'image/gif', '.gif'),
                  (b'RIFF', 'image/webp', '.webp'))
    for signature, mime, suffix in signatures:
        if data.startswith(signature) and (mime != 'image/webp' or data[8:12] == b'WEBP'):
            return (mime, suffix) if mime != 'image/png' or _valid_png(data) else None
    return None


def _notes(package: PptxPackage, slide_part: str, warnings: list[str], slide_number: int) -> str:
    notes_part = None
    for rid, rel in package.relationships(slide_part).items():
        if rel['type'].endswith('/notesSlide'):
            notes_part = package.resolve(slide_part, rid)
            break
    if not notes_part:
        return ''
    root = package.xml.get(notes_part)
    if root is None:
        warnings.append(f'幻灯片 {slide_number} 的演讲者备注结构无法读取')
        return ''
    values = []
    for shape in root.findall('.//p:sp', NS):
        ph = shape.find('./p:nvSpPr/p:nvPr/p:ph', NS)
        if ph is not None and ph.get('type') in {'sldImg', 'sldNum', 'dt', 'header', 'footer'}:
            continue
        values.extend(_paragraphs(shape))
    return '\n'.join(values)


def parse_pptx(path: Path, fallback_title: str) -> ParsedMaterial:
    package = read_package(path)
    presentation = package.xml.get('ppt/presentation.xml')
    if presentation is None:
        raise PptxParseError('PPTX 演示文稿主文件无法读取')
    slide_ids = presentation.findall('./p:sldIdLst/p:sldId', NS)
    ordered_parts = []
    rels = package.relationships('ppt/presentation.xml')
    for entry in slide_ids:
        rid = entry.get(f'{{{R}}}id', '')
        rel = rels.get(rid)
        if not rel or not rel['type'].endswith('/slide'):
            raise PptxParseError('PPTX 幻灯片顺序关系无效')
        part = package.resolve('ppt/presentation.xml', rid)
        if not part or part not in package.xml:
            raise PptxParseError('PPTX 幻灯片 XML 缺失')
        ordered_parts.append((entry.get('id', ''), part))
    if not ordered_parts:
        raise PptxParseError('PPTX 不包含幻灯片')
    if len(ordered_parts) > settings.pptx_max_blocks:
        raise PptxParseError('PPTX 幻灯片数量超过上限')

    warnings: list[str] = []
    blocks: list[dict] = []
    assets: list[dict] = []
    dedup: dict[str, dict] = {}
    remaining_cells = settings.pptx_max_blocks
    for slide_number, (slide_id, part) in enumerate(ordered_parts, 1):
        slide_warnings: list[str] = []
        root = package.xml[part]
        text_blocks = []
        tables = []
        images = []
        title = ''
        order = 0
        tree = root.find('.//p:spTree', NS)
        shapes = list(tree) if tree is not None else []
        for shape in shapes:
            kind = etree.QName(shape).localname
            if kind in {'nvGrpSpPr', 'grpSpPr', 'extLst'}:
                continue
            name, descr = _shape_name(shape)
            position = _shape_position(shape)
            if kind == 'sp':
                paragraphs = _paragraphs(shape)
                if paragraphs:
                    ph = shape.find('./p:nvSpPr/p:nvPr/p:ph', NS)
                    ph_type = ph.get('type', '') if ph is not None else ''
                    shape_title = '\n'.join(paragraphs)
                    role = 'subtitle' if ph_type == 'subTitle' else 'text'
                    if ph_type in {'title', 'ctrTitle'} and not title:
                        role = 'title'
                        title = shape_title
                    text_blocks.append({'order_index': order, 'role': role, 'name': name,
                                        'text': shape_title, 'paragraphs': paragraphs,
                                        'paragraph_levels': [int(level) if level in '012345678' and len(level) == 1 else 0
                                                             for p in shape.findall('.//a:p', NS) if _text(p).strip()
                                                             for level in p.xpath('./a:pPr/@lvl', namespaces=NS)[:1] or ['0']],
                                        'position_emu': position})
                    order += 1
            elif kind == 'graphicFrame':
                if shape.find('.//a:tbl', NS) is not None:
                    table = _table(shape, remaining_cells)
                    remaining_cells -= table['rows'] * table['columns']
                    table.update({'order_index': order, 'name': name, 'position_emu': _shape_position(shape)})
                    tables.append(table)
                    order += 1
                else:
                    slide_warnings.append(f'幻灯片 {slide_number} 包含未解析的图形对象：{name or kind}')
            elif kind == 'pic':
                blip = shape.find('.//a:blip', NS)
                rid = (blip.get(f'{{{R}}}embed') or blip.get(f'{{{R}}}link')) if blip is not None else None
                if not rid:
                    slide_warnings.append(f'幻灯片 {slide_number} 的图片没有可读取的内部关系')
                    continue
                target = package.resolve(part, rid)
                if not target:
                    slide_warnings.append(f'幻灯片 {slide_number} 引用了外部图片，未访问外部资源')
                    continue
                data = package.entries[target]
                valid = _image_type(data)
                if not valid:
                    slide_warnings.append(f'幻灯片 {slide_number} 的图片格式无法安全识别，未导入')
                    continue
                mime, suffix = valid
                digest = hashlib.sha256(data).hexdigest()
                key = dedup.get(digest, {}).get('key')
                if key is None:
                    key = f'image-{len(dedup) + 1}'
                    asset = {'key': key, 'filename': f'{key}{suffix}', 'mime_type': mime, 'data': data,
                             'caption': descr, 'locations': []}
                    dedup[digest] = asset
                    assets.append(asset)
                pos = _shape_position(shape)
                location = {'slide_number': slide_number, 'shape_name': name, 'position_emu': pos}
                dedup[digest]['locations'].append(location)
                images.append({'image_key': key, 'name': name, 'alt_text': descr, 'position_emu': pos, 'order_index': order})
                order += 1
            else:
                if kind in {'grpSp'}:
                    slide_warnings.append(f'幻灯片 {slide_number} 包含组合对象，未展开子对象')
                else:
                    slide_warnings.append(f'幻灯片 {slide_number} 包含未完整解析的对象：{kind}')
        if not title and text_blocks:
            title = text_blocks[0]['text']
            text_blocks[0]['role'] = 'title'
        notes = _notes(package, part, slide_warnings, slide_number)
        if not text_blocks and not tables and not images:
            slide_warnings.append(f'幻灯片 {slide_number} 为空白页，已保留页码')
        warnings.extend(slide_warnings)
        blocks.append({
            'id': f'slide-{slide_number}', 'content_type': 'slide',
            'content': {'slide_number': slide_number, 'title': title, 'text_blocks': text_blocks,
                        'tables': tables, 'images': images, 'speaker_notes': notes, 'warnings': slide_warnings},
            'hierarchy': [title] if title else [], 'order_index': slide_number - 1,
            'source_location': {'part': part, 'slide_id': slide_id, 'slide_number': slide_number},
            'material_refs': [],
            'metadata': {'slide_id': slide_id, 'slide_number': slide_number, 'title': title,
                         'layout_metadata': {'shape_order_is_xml_order': True}},
        })
    title = next((b['content']['title'] for b in blocks if b['content']['title']), fallback_title)
    source_sha = hashlib.sha256(path.read_bytes()).hexdigest()
    source = {'schema_version': 1, 'parser_version': 'pptx-v1', 'document_id': source_sha[:24],
              'source_type': 'pptx', 'source_name': path.name, 'source_sha256': source_sha,
              'blocks': blocks, 'point_sources': {}, 'warnings': list(dict.fromkeys(warnings))}
    chapter = ParsedChapter(title, _summarize([b['content']['title'] for b in blocks if b['content']['title']]), [])
    for block in blocks:
        number = block['content']['slide_number']
        point_title = block['content']['title'] or f'第 {number} 张幻灯片'
        point = ParsedSection(point_title, 2, source_block_ids=[block['id']])
        chapter.points.append(point)
    return ParsedMaterial(title, chapter.description, [chapter], source['warnings'],
                          {'chapters': 1, 'knowledgePoints': len(chapter.points), 'codeBlocks': 0,
                           'characters': sum(len(b['content']['title']) + sum(len(t['text']) for t in b['content']['text_blocks']) + len(b['content']['speaker_notes']) for b in blocks),
                           'sourceBlocks': len(blocks), 'images': len(assets),
                           'tables': sum(len(b['content']['tables']) for b in blocks)}, source, assets)

