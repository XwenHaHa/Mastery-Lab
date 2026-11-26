"""Recheck the existing Markdown/PDF fixtures without database or AI calls."""
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'apps/api'))
from app.services.md_parser import parse_markdown
from app.services.pdf_parser import parse_pdf, PdfNoTextError
fixtures=ROOT/'docs/qa/fixtures'
md=parse_markdown((fixtures/'advanced-python.md').read_text(encoding='utf-8-sig'),'fixture')
pdf=parse_pdf(fixtures/'pdf-asyncio-textlayer.pdf','fixture')
assert (md.stats['chapters'], md.stats['knowledgePoints'], md.stats['codeBlocks']) == (3,8,5), md.stats
assert (pdf.stats['pages'], pdf.stats['chapters'], pdf.stats['knowledgePoints'],pdf.stats['codeBlocks']) == (2,2,4,1), pdf.stats
assert all(point.text for chapter in pdf.chapters for point in chapter.points)
try:
    parse_pdf(fixtures/'pdf-scanned-like.pdf','scan')
except PdfNoTextError as error:
    scan={'rejected':True,'error':str(error)}
else:
    raise AssertionError('scanned PDF must fail explicitly')
print(json.dumps({'markdown':md.stats,'pdf':pdf.stats,'scan':scan,'database_access':False,'ai_calls':0},ensure_ascii=False,indent=2))
