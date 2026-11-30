"""Generate real OOXML PPTX acceptance decks using the locally installed python-pptx.
This helper is for fixtures only; python-pptx is not a runtime project dependency.
"""
from pathlib import Path
from pptx import Presentation
from pptx.util import Inches
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from PIL import Image, ImageDraw
from io import BytesIO

OUT = Path(__file__).parent
def diagram(colors, labels):
    image = Image.new('RGB', (240, 120), '#e6edf5')
    draw = ImageDraw.Draw(image)
    for i, (color, label) in enumerate(zip(colors, labels)):
        x = 12 + 76 * i
        draw.rounded_rectangle((x, 35, x + 62, 85), radius=8, fill=color)
        draw.text((x + 10, 53), label, fill='white')
        if i < len(labels) - 1:
            draw.line((x + 63, 60, x + 74, 60), fill='#20354d', width=2)
    buffer = BytesIO()
    image.save(buffer, format='PNG')
    return buffer.getvalue()


PNG = diagram(('#255989', '#1f7269', '#584689'), ('INPUT', 'PARSE', 'OUTPUT'))
SECOND_PNG = diagram(('#584689', '#1f7269', '#255989'), ('OPEN', 'SAVE', 'REVIEW'))

def note(slide, text):
    slide.notes_slide.notes_text_frame.text = text

# A: multiple layouts, title/body placeholders and separate text boxes.
p = Presentation()
s = p.slides.add_slide(p.slide_layouts[0]); s.shapes.title.text = '普通演示文稿'; s.placeholders[1].text = '第一页正文：保留标题和段落顺序。'; note(s, '第一张备注：讲解课程目标。')
s = p.slides.add_slide(p.slide_layouts[5]); s.shapes.title.text = '多个文本框'
for x, y, text in [(1, 2, '左侧内容'), (5, 2, '右侧内容')]:
    box = s.shapes.add_textbox(Inches(x), Inches(y), Inches(3), Inches(1)); box.text = text
note(s, '第二张备注与正文分开。')
s = p.slides.add_slide(p.slide_layouts[6])
p.save(OUT / '01-ordinary.pptx')

# B: image, table, notes, special chars and mixed layouts.
p = Presentation()
s = p.slides.add_slide(p.slide_layouts[5]); s.shapes.title.text = '\u590d\u6742\u8bfe\u4ef6\uff1a\u67b6\u6784\u4e0e\u6570\u636e'
box = s.shapes.add_textbox(Inches(0.8), Inches(1.2), Inches(5), Inches(0.8)); box.text = '\u03a9 / API\uff1a\u8f93\u5165 \u2192 \u5904\u7406 \u2192 \u8f93\u51fa'
s.shapes.add_picture(BytesIO(PNG), Inches(1), Inches(2.1), width=Inches(1.6)); s.shapes[-1].name = '\u67b6\u6784\u56fe'; s.shapes[-1].descr = '\u6570\u636e\u5904\u7406\u6d41\u7a0b\u793a\u610f'
table = s.shapes.add_table(3, 3, Inches(3), Inches(2), Inches(6), Inches(2)).table
for r, values in enumerate([('\u9636\u6bb5', '\u8f93\u5165', '\u8f93\u51fa'), ('\u89e3\u6790', 'PPTX', '\u7ed3\u6784\u5316\u6559\u6750')]):
    for c, value in enumerate(values): table.cell(r, c).text = value
table.cell(2, 0).merge(table.cell(2, 2)); table.cell(2, 0).text = '\u6a2a\u8de8\u4e09\u5217\u7684\u8bf4\u660e'
note(s, '备注：图片只作来源素材；表格概述\u89e3\u6790\u9636\u6bb5。')
s = p.slides.add_slide(p.slide_layouts[1]); s.shapes.title.text = '\u5c42\u7ea7\u5185\u5bb9'; s.placeholders[1].text = '\u7b2c\u4e00\u5c42\n\u7b2c\u4e8c\u5c42\n\u7279\u6b8a\u5b57\u7b26：<script>\u4e0d\u6267\u884c</script>'; s.placeholders[1].text_frame.paragraphs[1].level = 1
# Reuse the same image in another slide to exercise dedup by content.
s.shapes.add_picture(BytesIO(PNG), Inches(2), Inches(3), width=Inches(1))
s.shapes.add_picture(BytesIO(SECOND_PNG), Inches(4), Inches(3), width=Inches(1.6))
note(s, '\u7b2c\u4e8c\u9875\u5907\u6ce8\u542b\u6709 \u03a9 \u548c\u4ee3\u7801\u6587\u5b57\u3002')
p.save(OUT / '02-complex.pptx')

# C: blank slide, no notes, unusual characters, and text-only fallback layouts.
p = Presentation()
s = p.slides.add_slide(p.slide_layouts[6])
s = p.slides.add_slide(p.slide_layouts[5]); s.shapes.title.text = '\u5f02\u5e38\u8fb9\u754c\u4e0e\u7a7a\u767d\u9875'
box = s.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(1)); box.text = '\u6362\u884c\n\u5168\u89d2：ＡＢＣ；emoji：🚀'
chart = CategoryChartData(); chart.categories = ['A', 'B']; chart.add_series('Unsupported chart', (1, 2))
s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(3), Inches(5), Inches(2), chart)
s.shapes.add_table(1, 1, Inches(8), Inches(3), Inches(1), Inches(1)).table.cell(0, 0).text = '\u5355\u5143\u683c'
p.save(OUT / '03-boundaries.pptx')
(OUT / '04-corrupt.pptx').write_bytes(b'PK\x03\x04not-a-valid-zip')
print('Generated 3 valid PPTX decks and 1 corrupt upload fixture.')
