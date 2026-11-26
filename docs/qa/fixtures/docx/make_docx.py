"""Generate synthetic public test documents; no user data or network access."""
from pathlib import Path
from io import BytesIO
import base64
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Inches
ROOT = Path(__file__).parent
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAFgwJ/lK3Q6wAAAABJRU5ErkJggg==")
def link(p, text, url):
    h=OxmlElement('w:hyperlink'); h.set(qn('r:id'),p.part.relate_to(url, RT.HYPERLINK,is_external=True))
    r=OxmlElement('w:r'); t=OxmlElement('w:t'); t.text=text; r.append(t); h.append(r); p._p.append(h)
def main():
    d=Document(); d.add_heading('Python 基础教材',0)
    d.add_paragraph('开篇正文：先讲解，再练习。')
    d.add_heading('第一章 变量',1); d.add_paragraph('章节介绍不能丢失。')
    d.add_heading('变量赋值',2)
    p=d.add_paragraph('格式段 '); p.add_run('粗体').bold=True; p.add_run(' 斜体').italic=True
    p.add_run(' 下划线').underline=True; link(p,'官方文档','https://www.python.org/')
    p.add_run(' 中文 Ω 🚀 <script>alert(1)</script>')
    d.add_heading('深入理解',4); d.add_paragraph('结尾正文。'); d.save(ROOT/'01-basic.docx')
    d=Document(); d.add_heading('结构化教材',0); d.add_heading('集合',1)
    d.add_paragraph('第一步',style='List Number'); d.add_paragraph('第二步',style='List Number')
    d.add_paragraph('无序项目',style='List Bullet'); d.add_paragraph('嵌套项目',style='List Bullet 2')
    d.add_paragraph('表格之前'); table=d.add_table(rows=3, cols=3)
    for i,row in enumerate(table.rows):
        for j,c in enumerate(row.cells): c.text=f'R{i+1}C{j+1}'
    table.cell(0,0).merge(table.cell(0,1)).text='横合并'
    table.cell(1,0).merge(table.cell(2,0)).text='纵合并'
    nested=table.cell(2,2).add_table(rows=1,cols=1); nested.cell(0,0).text='嵌套表内容'
    p=d.add_paragraph('图前'); p.add_run().add_picture(BytesIO(PNG),width=Inches(0.4)); p.add_run('图后')
    d.add_paragraph().add_run().add_picture(BytesIO(PNG),width=Inches(0.4))
    d.add_paragraph('最终段落'); d.save(ROOT/'02-lists-tables-images.docx')
    d=Document(); d.add_paragraph('没有常规标题的教材正文')
    d.sections[0].header.paragraphs[0].text='页眉不属于教材正文'
    p=d.add_paragraph('浮动图示例'); r=p.add_run(); r.add_picture(BytesIO(PNG),width=Inches(0.4))
    inline=r._r.xpath('.//wp:inline')[0]; inline.tag=qn('wp:anchor')
    p=d.add_paragraph('对象：'); obj=OxmlElement('w:object'); p._p.append(obj)
    p=d.add_paragraph('公式：'); math=OxmlElement('m:oMath'); mr=OxmlElement('m:r'); mt=OxmlElement('m:t'); mt.text='x²'; mr.append(mt); math.append(mr); p._p.append(math)
    d.add_paragraph('末尾文字'); d.save(ROOT/'03-layout-boundaries.docx')
if __name__ == '__main__': main()
