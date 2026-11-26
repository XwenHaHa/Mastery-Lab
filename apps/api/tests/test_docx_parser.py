"""P2.1 deterministic parser contracts; generated documents only."""
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
import pytest
from docx import Document
from app.core.config import settings

FIXTURES = Path(__file__).resolve().parents[3] / 'docs/qa/fixtures/docx'

def parse(path, title='fallback'):
    from app.services.docx_parser import parse_docx
    return parse_docx(path, title)

def walk(blocks):
    for b in blocks:
        yield b
        for c in b.get('content',{}).get('cells',[]):
            yield from walk(c['blocks'])

def rewrite(tmp_path, transform):
    with ZipFile(FIXTURES/'01-basic.docx') as src:
        entries={i.filename:src.read(i) for i in src.infolist()}
    transform(entries)
    path=tmp_path/'changed.docx'
    with ZipFile(path,'w',ZIP_DEFLATED) as dst:
        for name,data in entries.items(): dst.writestr(name,data)
    return path

def test_basic_order_format_hierarchy_and_links():
    result=parse(FIXTURES/'01-basic.docx')
    assert result.title=='Python 基础教材'
    source=result.source_document
    assert source['source_type']=='docx'
    blocks=source['blocks']
    assert [b['order_index'] for b in blocks]==list(range(len(blocks)))
    assert [b['source_location']['paragraph_index'] for b in blocks]==list(range(1,len(blocks)+1))
    assert any(b['metadata'].get('heading_level')==4 for b in blocks)
    para=next(b for b in blocks if '格式段' in b['content'].get('text',''))
    assert any(r.get('bold') for r in para['content']['runs'])
    assert any(r.get('italic') for r in para['content']['runs'])
    assert any(r.get('underline') for r in para['content']['runs'])
    assert any(r.get('href')=='https://www.python.org/' for r in para['content']['runs'])
    all_text='\n'.join(p.text for c in result.chapters for p in c.points)
    for text in ('开篇正文','章节介绍不能丢失','格式段','粗体','官方文档','Ω','🚀'):
        assert text in all_text
    assert all(p.source_block_ids for c in result.chapters for p in c.points)

def test_lists_tables_images_and_positions():
    result=parse(FIXTURES/'02-lists-tables-images.docx')
    blocks=result.source_document['blocks']
    lists=[b for b in blocks if b['content_type']=='list_item']
    assert len(lists)==4
    assert lists[0]['metadata']['list']['ordered'] is True
    assert lists[2]['metadata']['list']['ordered'] is False
    assert lists[3]['metadata']['list']['level']>lists[2]['metadata']['list']['level']
    table=next(b for b in blocks if b['content_type']=='table')['content']
    assert (table['rows'],table['columns'])==(3,3)
    assert any(c['col_span']==2 for c in table['cells'])
    assert any(c['row_span']==2 for c in table['cells'])
    assert any('嵌套表内容' in b['content'].get('text','') for b in walk(blocks))
    para=next(b for b in blocks if '图前' in b['content'].get('text',''))
    runs=para['content']['runs']; image_idx=next(i for i,r in enumerate(runs) if r.get('image_key'))
    assert runs[image_idx-1]['text']=='图前' and runs[image_idx+1]['text']=='图后'
    assert len(result.assets)==1
    assert len(result.assets[0]['locations'])==2
    assert result.assets[0]['data'].startswith(b'\x89PNG')
    text='\n'.join(p.text for c in result.chapters for p in c.points)
    assert '第一步' in text and '最终段落' in text and '嵌套表内容' in text

def test_boundary_objects_are_reported_not_invented():
    result=parse(FIXTURES/'03-layout-boundaries.docx')
    warnings=' '.join(result.warnings)
    for word in ('页眉','浮动','对象','公式','标题'): assert word in warnings
    text=' '.join(p.text for c in result.chapters for p in c.points)
    assert '末尾文字' in text
    assert 'x²' in text

@pytest.mark.parametrize('kind',['empty','notzip','emptydoc','traversal','dtd','missing','macro','bomb','badxml'])
def test_invalid_documents_rejected(tmp_path,kind):
    path=tmp_path/'bad.docx'
    if kind=='empty': path.write_bytes(b'')
    elif kind=='notzip': path.write_bytes(b'not a document')
    elif kind=='emptydoc': Document().save(path)
    else:
        def change(entries):
            if kind=='traversal': entries['../escape.xml']=b'<x/>'
            if kind=='dtd': entries['word/document.xml']=b'<!DOCTYPE x [<!ENTITY a SYSTEM "file:///secret">]><x>&a;</x>'
            if kind=='missing': entries.pop('word/document.xml')
            if kind=='macro': entries['word/vbaProject.bin']=b'macro'
            if kind=='bomb': entries['word/bomb.xml']=b'0'*(2*1024*1024)
            if kind=='badxml': entries['word/document.xml']=b'<broken'
        path=rewrite(tmp_path,change)
    from app.services.docx_parser import DocxParseError
    with pytest.raises(DocxParseError): parse(path)

def test_resource_limits(tmp_path,monkeypatch):
    from app.services.docx_parser import DocxParseError
    monkeypatch.setattr(settings,'docx_max_entries',2)
    with pytest.raises(DocxParseError,match='条目'): parse(FIXTURES/'01-basic.docx')

def test_block_limit(monkeypatch):
    from app.services.docx_parser import DocxParseError
    monkeypatch.setattr(settings,'docx_max_blocks',2)
    with pytest.raises(DocxParseError,match='内容块'): parse(FIXTURES/'01-basic.docx')

def test_external_images_not_fetched_and_bad_links_disabled(tmp_path):
    def change(entries):
        entries['word/_rels/document.xml.rels']=entries['word/_rels/document.xml.rels'].replace(b'https://www.python.org/',b'file:///C:/secret')
    result=parse(rewrite(tmp_path,change))
    assert not any(r.get('href','').startswith('file:') for b in walk(result.source_document['blocks']) for r in b['content'].get('runs',[]))
    assert result.warnings


def test_image_only_document_is_meaningful(tmp_path):
    from base64 import b64decode
    doc=Document()
    doc.add_picture(BytesIO(b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAFgwJ/lK3Q6wAAAABJRU5ErkJggg==')))
    path=tmp_path/'image-only.docx'; doc.save(path)
    assert len(parse(path).assets)==1

def test_exact_code_and_links_survive_teaching_projection(tmp_path):
    d=Document(); d.add_paragraph('user_name = [n * 2 for n in range(3)] # $value')
    path=tmp_path/'code.docx'; d.save(path)
    result=parse(path)
    assert 'user_name = [n * 2 for n in range(3)] # $value' in result.chapters[0].points[0].text


def test_root_relative_relationships_supported(tmp_path):
    def change(entries):
        entries['_rels/.rels']=entries['_rels/.rels'].replace(b'Target="word/document.xml"',b'Target="/word/document.xml"')
    assert parse(rewrite(tmp_path,change)).title=='Python 基础教材'


def test_fake_content_types_not_accepted(tmp_path):
    def change(entries): entries['[Content_Types].xml']=b'<Types/>'
    from app.services.docx_parser import DocxParseError
    with pytest.raises(DocxParseError): parse(rewrite(tmp_path,change))


def test_image_alt_and_external_reference(tmp_path):
    from lxml import etree
    from docx.oxml.ns import qn
    with ZipFile(FIXTURES/'02-lists-tables-images.docx') as src:
        entries={i.filename:src.read(i) for i in src.infolist()}
    root=etree.fromstring(entries['word/document.xml'])
    root.find('.//'+qn('wp:docPr')).set('descr','图示：集合结构')
    entries['word/document.xml']=etree.tostring(root)
    path=tmp_path/'alt.docx'
    with ZipFile(path,'w',ZIP_DEFLATED) as dst:
        for name,data in entries.items(): dst.writestr(name,data)
    result=parse(path)
    assert any(r.get('text')=='图示：集合结构' for b in walk(result.source_document['blocks']) for r in b['content'].get('runs',[]))
    rels=etree.fromstring(entries['word/_rels/document.xml.rels'])
    for rel in rels:
        if rel.get('Type','').endswith('/image'):
            rel.set('Target','https://example.invalid/private.png'); rel.set('TargetMode','External')
    entries['word/_rels/document.xml.rels']=etree.tostring(rels)
    with ZipFile(path,'w',ZIP_DEFLATED) as dst:
        for name,data in entries.items(): dst.writestr(name,data)
    result=parse(path)
    assert not result.assets
    assert any('外部图片' in w for w in result.warnings)


def test_alternate_content_image_is_not_duplicated(tmp_path):
    from lxml import etree
    from copy import deepcopy
    from docx.oxml.ns import qn
    ns='http://schemas.openxmlformats.org/markup-compatibility/2006'
    with ZipFile(FIXTURES/'02-lists-tables-images.docx') as src:
        entries={i.filename:src.read(i) for i in src.infolist()}
    root=etree.fromstring(entries['word/document.xml'])
    drawing=root.find('.//'+qn('w:drawing')); parent=drawing.getparent()
    alternate=etree.Element('{'+ns+'}AlternateContent')
    choice=etree.SubElement(alternate,'{'+ns+'}Choice'); choice.set('Requires','wps'); choice.append(deepcopy(drawing))
    fallback=etree.SubElement(alternate,'{'+ns+'}Fallback'); fallback.append(deepcopy(drawing))
    parent.replace(drawing,alternate); entries['word/document.xml']=etree.tostring(root)
    path=tmp_path/'alternate.docx'
    with ZipFile(path,'w',ZIP_DEFLATED) as dst:
        for name,data in entries.items(): dst.writestr(name,data)
    result=parse(path)
    assert len(result.assets[0]['locations'])==2


def test_xml_node_budget(monkeypatch):
    from app.services.docx_parser import DocxParseError
    monkeypatch.setattr(settings,'docx_max_xml_nodes',10)
    with pytest.raises(DocxParseError,match='XML'): parse(FIXTURES/'01-basic.docx')

def test_unhandled_graphics_and_textboxes_are_explicit(tmp_path):
    from docx.oxml import OxmlElement
    d=Document(); p=d.add_paragraph('正文')
    drawing=OxmlElement('w:drawing'); graphic=OxmlElement('a:graphic'); data=OxmlElement('a:graphicData')
    data.set('uri','http://schemas.openxmlformats.org/drawingml/2006/chart'); graphic.append(data); drawing.append(graphic); p.add_run()._r.append(drawing)
    box=OxmlElement('w:txbxContent'); bp=OxmlElement('w:p'); br=OxmlElement('w:r'); bt=OxmlElement('w:t'); bt.text='文本框文字'; br.append(bt); bp.append(br); box.append(bp); p._p.append(box)
    path=tmp_path/'chart.docx'; d.save(path); result=parse(path)
    assert any('图表' in w for w in result.warnings)
    assert any('文本框' in w for w in result.warnings)
    assert '文本框文字' in result.chapters[0].points[0].text


def test_blank_table_is_not_meaningful(tmp_path):
    from app.services.docx_parser import DocxParseError
    d=Document(); d.add_table(rows=1,cols=1); path=tmp_path/'blank.docx'; d.save(path)
    with pytest.raises(DocxParseError): parse(path)


def test_custom_style_inheritance_and_outline_override(tmp_path):
    from docx.enum.style import WD_STYLE_TYPE
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    d=Document(); style=d.styles.add_style('CustomSection',WD_STYLE_TYPE.PARAGRAPH); style.base_style=d.styles['Heading 2']
    d.add_paragraph('继承二级标题',style='CustomSection')
    p=d.add_paragraph('正文覆盖',style='Heading 1'); outline=OxmlElement('w:outlineLvl'); outline.set(qn('w:val'),'9'); p._p.get_or_add_pPr().append(outline)
    path=tmp_path/'styles.docx'; d.save(path); blocks=parse(path).source_document['blocks']
    assert blocks[0]['metadata']['heading_level']==2
    assert blocks[1]['content_type']=='paragraph'

def test_table_technical_text_not_rewritten(tmp_path):
    d=Document(); table=d.add_table(rows=1,cols=1)
    table.cell(0,0).text='mask = left | right\nuser_name = 1'
    path=tmp_path/'table-code.docx'; d.save(path)
    text=parse(path).chapters[0].points[0].text
    assert 'mask = left | right' in text
    assert 'user_name = 1' in text

def test_macro_relationship_rejected_even_with_renamed_part(tmp_path):
    from lxml import etree
    from app.services.docx_parser import DocxParseError
    def change(entries):
        entries['word/hidden.bin']=b'macro'
        root=etree.fromstring(entries['word/_rels/document.xml.rels'])
        rel=etree.SubElement(root,'{http://schemas.openxmlformats.org/package/2006/relationships}Relationship')
        rel.set('Id','hiddenMacro'); rel.set('Target','hidden.bin')
        rel.set('Type','http://schemas.microsoft.com/office/2006/relationships/vbaProject')
        entries['word/_rels/document.xml.rels']=etree.tostring(root)
    with pytest.raises(DocxParseError): parse(rewrite(tmp_path,change))
