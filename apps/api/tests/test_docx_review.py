"""Regressions from the independent P2.1 parser review."""
import json
import struct
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from base64 import b64decode

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from app.core.config import settings
from app.services.docx_parser import parse_docx, DocxParseError

FIXTURES=Path(__file__).resolve().parents[3]/'docs/qa/fixtures/docx'
PNG=b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAFgwJ/lK3Q6wAAAABJRU5ErkJggg==')

def test_heading_repetition_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(settings,'docx_max_source_bytes',100000)
    d=Document(); d.add_heading('长标题'*1000,1)
    for _ in range(100): d.add_paragraph('正文')
    p=tmp_path/'large.docx'; d.save(p)
    with pytest.raises(DocxParseError,match='来源'): parse_docx(p,'x')

def test_utf16_macro_type(tmp_path):
    with ZipFile(FIXTURES/'01-basic.docx') as z: entries={n:z.read(n) for n in z.namelist()}
    root=etree.fromstring(entries['[Content_Types].xml'])
    item=etree.SubElement(root,'{http://schemas.openxmlformats.org/package/2006/content-types}Override')
    item.set('PartName','/word/renamed.bin'); item.set('ContentType','application/vnd.ms-office.vbaProject')
    entries['[Content_Types].xml']=etree.tostring(root,encoding='utf-16',xml_declaration=True)
    entries['word/renamed.bin']=b'macro'
    p=tmp_path/'macro.docx'
    with ZipFile(p,'w',ZIP_DEFLATED) as z:
        for name,data in entries.items(): z.writestr(name,data)
    with pytest.raises(DocxParseError): parse_docx(p,'x')

@pytest.mark.parametrize('kind',['object','chart','external'])
def test_unsupported_only_not_a_course(tmp_path,kind):
    d=Document(); p=d.add_paragraph()
    if kind=='object': p._p.append(OxmlElement('w:object'))
    elif kind=='chart':
        drawing=OxmlElement('w:drawing'); graphic=OxmlElement('a:graphicData'); graphic.set('uri','chart'); drawing.append(graphic); p._p.append(drawing)
    else:
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        rid=p.part.relate_to('https://example.invalid/x.png',RT.IMAGE,is_external=True)
        blip=OxmlElement('a:blip'); blip.set(qn('r:link'),rid); p._p.append(blip)
    path=tmp_path/(kind+'.docx'); d.save(path)
    with pytest.raises(DocxParseError): parse_docx(path,'x')

@pytest.mark.parametrize('kind',['row','cell'])
def test_table_content_control_retains_text(tmp_path,kind):
    d=Document(); d.add_paragraph('前文'); t=d.add_table(rows=1,cols=1); t.cell(0,0).text='控件里的课程正文'
    child=t._tbl.tr_lst[0] if kind=='row' else t._tbl.tr_lst[0].tc_lst[0]
    parent=child.getparent(); wrapper=OxmlElement('w:sdt'); content=OxmlElement('w:sdtContent')
    parent.replace(child,wrapper); wrapper.append(content); content.append(child)
    p=tmp_path/'control.docx'; d.save(p)
    result=parse_docx(p,'x')
    assert '控件里的课程正文' in '\n'.join(p.text for c in result.chapters for p in c.points)

def test_image_in_merge_continuation(tmp_path):
    d=Document(); t=d.add_table(rows=2,cols=1); t.cell(0,0).merge(t.cell(1,0)).text='合并起点'
    tc=t._tbl.tr_lst[1].tc_lst[0]
    from docx.text.paragraph import Paragraph
    Paragraph(tc.p_lst[0],t.cell(0,0)).add_run().add_picture(BytesIO(PNG))
    p=tmp_path/'merged.docx'; d.save(p)
    result=parse_docx(p,'x')
    assert len(result.assets)==1
    assert result.assets[0]['locations'][0]['row']==2

def test_inline_hyphen_and_symbol(tmp_path):
    d=Document(); p=d.add_paragraph('non'); p.add_run()._r.append(OxmlElement('w:noBreakHyphen')); p.add_run('blocking')
    sym=OxmlElement('w:sym'); sym.set(qn('w:font'),'Wingdings'); sym.set(qn('w:char'),'F021'); p.add_run()._r.append(sym)
    path=tmp_path/'symbols.docx'; d.save(path); result=parse_docx(path,'x')
    assert 'non‑blocking' in result.source_document['blocks'][0]['content']['text']
    assert any('符号' in w for w in result.warnings)

def test_corrupt_deflate_safe_error(tmp_path):
    p=tmp_path/'deflate.docx'; raw=bytearray((FIXTURES/'01-basic.docx').read_bytes())
    with ZipFile(BytesIO(raw)) as z: info=z.getinfo('word/document.xml')
    offset=info.header_offset
    namesize, extrasize=struct.unpack_from('<HH',raw,offset+26)
    start=offset+30+namesize+extrasize; raw[start]=(raw[start]&~6)|6
    p.write_bytes(raw)
    with pytest.raises(DocxParseError): parse_docx(p,'x')

def test_zip_decompression_read_is_bounded(monkeypatch):
    import zipfile
    lengths=[]; original=zipfile.ZipExtFile.read
    def checked(self,n=-1):
        lengths.append(n)
        return original(self,n)
    monkeypatch.setattr(zipfile.ZipExtFile,'read',checked)
    parse_docx(FIXTURES/'01-basic.docx','x')
    assert lengths and all(0<n<=65536 for n in lengths)

def table_property(parent, name, value):
    element = OxmlElement('w:' + name)
    element.set(qn('w:val'), str(value))
    parent.append(element)


def test_omitted_table_columns_preserve_before_and_after(tmp_path):
    document = Document()
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = 'sparse cell'
    table._tbl.remove(table._tbl.tblGrid)
    row_props = table._tbl.tr_lst[0].get_or_add_trPr()
    table_property(row_props, 'gridBefore', 2)
    table_property(row_props, 'gridAfter', 3)
    path = tmp_path / 'omitted.docx'
    document.save(path)
    content = parse_docx(path, 'x').source_document['blocks'][0]['content']
    assert content['columns'] == 6
    assert content['cells'][0]['column'] == 3


@pytest.mark.parametrize('prop,value', [('gridBefore', -2), ('gridAfter', -1), ('gridSpan', 0)])
def test_invalid_table_coordinates_rejected(tmp_path, prop, value):
    document = Document()
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = 'invalid coordinates'
    parent = table.cell(0, 0)._tc.get_or_add_tcPr() if prop == 'gridSpan' else table._tbl.tr_lst[0].get_or_add_trPr()
    table_property(parent, prop, value)
    path = tmp_path / 'invalid-grid.docx'
    document.save(path)
    with pytest.raises(DocxParseError):
        parse_docx(path, 'x')


def test_sparse_table_display_area_is_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, 'docx_max_blocks', 50)
    document = Document()
    table = document.add_table(rows=10, cols=1)
    for row in table.rows:
        row.cells[0].text = 'sparse'
        table_property(row._tr.get_or_add_trPr(), 'gridBefore', 10)
    path = tmp_path / 'sparse.docx'
    document.save(path)
    with pytest.raises(DocxParseError):
        parse_docx(path, 'x')


def test_multiple_tables_share_display_area_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, 'docx_max_blocks', 50)
    document = Document()
    for _ in range(3):
        table = document.add_table(rows=5, cols=1)
        for row in table.rows:
            row.cells[0].text = 'sparse'
            table_property(row._tr.get_or_add_trPr(), 'gridBefore', 4)
    path = tmp_path / 'many-sparse.docx'
    document.save(path)
    with pytest.raises(DocxParseError):
        parse_docx(path, 'x')

def test_custom_list_style_cannot_create_unbounded_preview_nesting(tmp_path):
    document = Document()
    document.styles['List Bullet'].name = 'List Bullet 99999'
    document.add_paragraph('nested item', style=document.styles['List Bullet 99999'])
    path = tmp_path / 'deep-list.docx'
    document.save(path)
    result = parse_docx(path, 'x')
    item = result.source_document['blocks'][0]['metadata']['list']
    assert item['level'] == 8
    assert any('列表层级' in warning for warning in result.warnings)
