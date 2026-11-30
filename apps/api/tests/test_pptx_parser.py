from __future__ import annotations

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from app.services.pptx_package import PptxParseError, read_package
from app.services.pptx_parser import parse_pptx

P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'
SLIDE_TYPE = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide'


def rels(*items: tuple[str, str, str, str]) -> str:
    body = ''.join(f'<Relationship Id="{i}" Type="{t}" Target="{v}"{f" TargetMode=\"{m}\"" if m else ""}/>' for i, t, v, m in items)
    return f'<Relationships xmlns="{PKG}">{body}</Relationships>'


def shape(shape_id: int, name: str, text: str, x: int, y: int, *, placeholder: str = '') -> str:
    ph = f'<p:ph type="{placeholder}"/>' if placeholder else ''
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="{name}"/><p:cNvSpPr/><p:nvPr>{ph}</p:nvPr></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="120" cy="60"/></a:xfrm></p:spPr>'
            f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>')


def picture(rel_id='rImage', external=False):
    relation = 'r:link' if external else 'r:embed'
    return (f'<p:pic><p:nvPicPr><p:cNvPr id="9" name="图 1" descr="架构示意"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
            f'<p:blipFill><a:blip {relation}="{rel_id}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
            '<p:spPr><a:xfrm><a:off x="50" y="70"/><a:ext cx="80" cy="90"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')


def table_shape() -> str:
    return (f'<p:graphicFrame xmlns:p="{P}" xmlns:a="{A}"><p:nvGraphicFramePr><p:cNvPr id="8" name="表格 1"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
            '<p:xfrm><a:off x="10" y="20"/><a:ext cx="100" cy="80"/></p:xfrm><a:graphic><a:graphicData><a:tbl>'
            '<a:tblGrid><a:gridCol w="50"/><a:gridCol w="50"/><a:gridCol w="50"/></a:tblGrid>'
            '<a:tr h="40"><a:tc gridSpan="2"><a:txBody><a:p><a:r><a:t>单元格甲</a:t></a:r></a:p></a:txBody><a:tcPr/></a:tc><a:tc hMerge="1"><a:txBody><a:p/></a:txBody><a:tcPr/></a:tc>'
            '<a:tc><a:txBody><a:p><a:r><a:t>单元格乙</a:t></a:r></a:p></a:txBody><a:tcPr/></a:tc></a:tr>'
            '</a:tbl></a:graphicData></a:graphic></p:graphicFrame>')

def slide_xml(shapes: str) -> str:
    return (f'<p:sld xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{R}"><p:cSld><p:spTree>'
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            f'<p:grpSpPr/>{shapes}</p:spTree></p:cSld></p:sld>')


def make_pptx(path: Path, *, empty_third=False, with_image=False, external_image=False, with_table=False, title_only=False):
    slides = '<p:sldId id="9" r:id="rSecond"/><p:sldId id="3" r:id="rFirst"/>'
    content = ''
    rel_items = [('rFirst', SLIDE_TYPE, 'slides/slide1.xml', ''), ('rSecond', SLIDE_TYPE, 'slides/slide2.xml', '')]
    if empty_third:
        slides += '<p:sldId id="15" r:id="rThird"/>'
        rel_items.append(('rThird', SLIDE_TYPE, 'slides/slide3.xml', ''))
        content += '<Override PartName="/ppt/slides/slide3.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
    entries = {
        '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/><Override PartName="/ppt/slides/slide1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/><Override PartName="/ppt/slides/slide2.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>' + content + '</Types>',
        '_rels/.rels': rels(('rRoot', 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument', 'ppt/presentation.xml', '')),
        'ppt/presentation.xml': f'<p:presentation xmlns:p="{P}" xmlns:r="{R}"><p:sldIdLst>{slides}</p:sldIdLst></p:presentation>',
        'ppt/_rels/presentation.xml.rels': rels(*rel_items),
        'ppt/slides/slide1.xml': slide_xml(shape(2, 'Title', '第二页', 400, 200, placeholder='title') + shape(3, 'Body', '正文二', 500, 500)),
        'ppt/slides/slide2.xml': slide_xml(shape(2, 'Title', '只含标题的课件' if title_only else '课程标题', 100, 200, placeholder='title') + ('' if title_only else shape(3, 'Body', '第一段', 100, 500) + (table_shape() if with_table else '') + (picture('rExt' if external_image else 'rImage', external=external_image) if with_image or external_image else ''))),
        'ppt/slides/_rels/slide2.xml.rels': rels(('rNotes', f'{R}/notesSlide', '../notesSlides/notesSlide1.xml', ''), *([(('rImage', f'{R}/image', '../media/image1.png', ''))] if with_image else []), *([(('rExt', f'{R}/image', 'https://example.invalid/image.png', 'External'))] if external_image else [])),
        'ppt/notesSlides/notesSlide1.xml': f'<p:notes xmlns:p="{P}" xmlns:a="{A}"><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>{shape(2, "Notes", "讲者备注", 0, 0)}</p:spTree></p:cSld></p:notes>',
    }
    if with_image:
        entries['ppt/media/image1.png'] = __import__('base64').b64decode('iVBORw0KGgoAAAANSUhEUgAAAAMAAAACCAIAAAASFvFNAAAAFElEQVR4nGM0zl/JAAZMEIqBgQEAFwwBT507bs4AAAAASUVORK5CYII=')
    if empty_third:
        entries['ppt/slides/slide3.xml'] = slide_xml('')
    with ZipFile(path, 'w', ZIP_DEFLATED) as zf:
        for name, value in entries.items():
            zf.writestr(name, value)
    return path


def test_slide_relationship_order_text_geometry_and_notes_are_preserved(tmp_path):
    parsed = parse_pptx(make_pptx(tmp_path / 'deck.pptx'), 'fallback')
    source = parsed.source_document
    assert source['parser_version'] == 'pptx-v1'
    assert [b['metadata']['slide_number'] for b in source['blocks']] == [1, 2]
    first = source['blocks'][0]['content']
    assert first['title'] == '课程标题'
    assert [x['text'] for x in first['text_blocks']] == ['课程标题', '第一段']
    assert first['text_blocks'][0]['position_emu'] == {'x': 100, 'y': 200, 'cx': 120, 'cy': 60}
    assert first['speaker_notes'] == '讲者备注'
    assert parsed.chapters[0].points[0].source_block_ids == [source['blocks'][0]['id']]


def test_empty_slide_is_kept_as_a_numbered_content_unit(tmp_path):
    parsed = parse_pptx(make_pptx(tmp_path / 'deck.pptx', empty_third=True), 'fallback')
    assert [b['metadata']['slide_number'] for b in parsed.source_document['blocks']] == [1, 2, 3]
    assert parsed.chapters[0].points[2].title == '第 3 张幻灯片'
    assert any('空白页' in warning for warning in parsed.warnings)


def test_image_relationship_is_deduplicated_and_keeps_location_and_alt_text(tmp_path):
    parsed = parse_pptx(make_pptx(tmp_path / 'deck.pptx', with_image=True), 'fallback')
    assert len(parsed.assets) == 1
    image = parsed.source_document['blocks'][0]['content']['images'][0]
    assert image['alt_text'] == '架构示意'
    assert image['position_emu'] == {'x': 50, 'y': 70, 'cx': 80, 'cy': 90}
    assert parsed.assets[0]['locations'][0]['slide_number'] == 1


def test_external_relationship_is_not_fetched_or_followed(tmp_path):
    parsed = parse_pptx(make_pptx(tmp_path / 'deck.pptx', external_image=True), 'fallback')
    assert any('外部图片' in warning for warning in parsed.warnings)
    assert parsed.assets == []


@pytest.mark.parametrize('name,value', [
    ('../escape.xml', '<x/>'),
    ('ppt/slides/bad.xml', '<!DOCTYPE x [<!ENTITY e SYSTEM "file:///secret">]><x>&e;</x>'),
])
def test_unsafe_package_parts_are_rejected(tmp_path, name, value):
    path = make_pptx(tmp_path / 'deck.pptx')
    with ZipFile(path, 'a') as zf:
        zf.writestr(name, value)
    with pytest.raises(PptxParseError):
        read_package(path)


def test_corrupt_zip_is_returned_as_parse_error(tmp_path):
    path = tmp_path / 'broken.pptx'
    path.write_bytes(b'PK\x03\x04invalid zip')
    with pytest.raises(PptxParseError):
        parse_pptx(path, 'fallback')




def test_table_structure_cell_order_and_geometry_are_preserved(tmp_path):
    parsed = parse_pptx(make_pptx(tmp_path / 'table.pptx', with_table=True), 'fallback')
    table = parsed.source_document['blocks'][0]['content']['tables'][0]
    assert (table['rows'], table['columns']) == (1, 3)
    assert [(cell['column'], cell['text'], cell['h_merge']) for cell in table['cells']] == [(0, '单元格甲', False), (1, '', True), (2, '单元格乙', False)]
    assert table['cells'][0]['col_span'] == 2
    assert table['position_emu'] == {'x': 10, 'y': 20, 'cx': 100, 'cy': 80}


FIXTURES = Path(__file__).resolve().parents[3] / 'docs' / 'qa' / 'fixtures' / 'pptx'


def test_real_ooxml_fixture_decks_extract_notes_tables_reused_images_and_blank_pages():
    ordinary = parse_pptx(FIXTURES / '01-ordinary.pptx', 'ordinary')
    assert len(ordinary.source_document['blocks']) == 3
    assert ordinary.source_document['blocks'][0]['content']['title'] == '普通演示文稿'
    assert ordinary.source_document['blocks'][2]['metadata']['slide_number'] == 3
    complex_deck = parse_pptx(FIXTURES / '02-complex.pptx', 'complex')
    assert complex_deck.stats['tables'] == 1
    assert complex_deck.stats['images'] == 2
    assert complex_deck.source_document['blocks'][1]['content']['text_blocks'][1]['paragraph_levels'] == [0, 1, 0]
    assert len(complex_deck.assets[0]['locations']) == 2
    assert complex_deck.source_document['blocks'][0]['content']['speaker_notes'].startswith('备注：')
    assert complex_deck.source_document['blocks'][0]['content']['tables'][0]['cells'][0]['text'] == '阶段'
    boundaries = parse_pptx(FIXTURES / '03-boundaries.pptx', 'boundaries')
    assert boundaries.source_document['blocks'][0]['metadata']['slide_number'] == 1
    assert any('空白页' in warning for warning in boundaries.warnings)
    assert any('未解析的图形对象' in warning for warning in boundaries.warnings)


@pytest.mark.parametrize('field, ceiling, message', [
    ('pptx_max_entries', 1, '条目数'),
    ('pptx_max_uncompressed_bytes', 5, '解压大小'),
    ('pptx_max_compression_ratio', 1, '压缩比'),
    ('pptx_max_xml_nodes', 1, 'XML 节点'),
    ('pptx_max_blocks', 1, '幻灯片数量'),
])
def test_package_budgets(tmp_path, monkeypatch, field, ceiling, message):
    from app.core.config import settings

    path = make_pptx(tmp_path / 'bounded.pptx')
    monkeypatch.setattr(settings, field, ceiling)
    with pytest.raises(PptxParseError, match=message):
        parse_pptx(path, 'fallback')


def test_duplicate_parts_are_rejected(tmp_path):
    path = make_pptx(tmp_path / 'duplicate.pptx')
    with ZipFile(path, 'a') as archive, pytest.warns(UserWarning, match='Duplicate name'):
        archive.writestr('ppt/presentation.xml', '<duplicate/>')
    with pytest.raises(PptxParseError, match='重复'):
        read_package(path)


def test_internal_relationships_cannot_escape_the_package(tmp_path):
    path = make_pptx(tmp_path / 'relationship.pptx')
    with ZipFile(path, 'a') as archive:
        archive.writestr('ppt/_rels/test.xml.rels', rels(('r1', SLIDE_TYPE, '%2e%2e/%2e%2e/outside.xml', '')))
    with pytest.raises(PptxParseError, match='超出文档包'):
        read_package(path)


def test_corrupt_embedded_png_reports_warning_without_discarding_slide(tmp_path):
    from io import BytesIO

    path = make_pptx(tmp_path / 'bad-image.pptx', with_image=True)
    with ZipFile(BytesIO(path.read_bytes())) as original, ZipFile(path, 'w', ZIP_DEFLATED) as patched:
        for name in original.namelist():
            data = original.read(name)
            if name == 'ppt/media/image1.png':
                index = data.index(b'IDAT') + 4
                data = data[:index] + bytes([data[index] ^ 1]) + data[index+1:]
            patched.writestr(name, data)
    result = parse_pptx(path, 'fallback')
    assert result.assets == []
    assert len(result.source_document['blocks']) == 2
    assert any('图片' in warning and '未导入' in warning for warning in result.warnings)
