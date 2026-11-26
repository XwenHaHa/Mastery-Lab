"""Ordered, local-only OOXML extraction; unsupported layout is never invented."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from docx.oxml.ns import qn

from ..core.config import settings
from .docx_package import DocxParseError, read_package, relation_target
from .source_document import project_document

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
M = 'http://schemas.openxmlformats.org/officeDocument/2006/math'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
WP = 'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'
PART = 'word/document.xml'


def val(element, name, default=None):
    child = element.find(qn(name)) if element is not None else None
    return child.get(qn('w:val'), default) if child is not None else default


def integer(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class Extractor:
    def __init__(self, entries, xml):
        self.entries, self.xml = entries, xml
        self.warnings: list[str] = []
        self.warning_set: set[str] = set()
        self.source_bytes = 1024
        self.table_grid_cells = 0
        self.assets: dict[str, dict] = {}
        self.count = self.paragraph_count = self.table_count = 0
        self.hierarchy: list[dict] = []
        self.styles = {s.get(qn('w:styleId')): s for s in xml.get('word/styles.xml', [])}
        self.rels = {r.get('Id'): r for r in xml.get('word/_rels/document.xml.rels', [])}
        self.nums = {n.get(qn('w:numId')): n for n in xml.get('word/numbering.xml', []) if n.tag == qn('w:num')}
        self.abstracts = {n.get(qn('w:abstractNumId')): n for n in xml.get('word/numbering.xml', []) if n.tag == qn('w:abstractNum')}
        self.counters: dict[tuple[str, int], int] = {}

    def warn(self, message, location=None):
        suffix = ''
        if location:
            suffix = f"（{PART}，段落 {location['paragraph_index']}）" if 'paragraph_index' in location else f"（{PART}，表格 {location.get('table_index', '?')}）"
        text = message + suffix
        if text not in self.warning_set:
            self.source_bytes += len(text.encode('utf-8')) + 8
            self.check_source_budget()
            self.warning_set.add(text)
            self.warnings.append(text)

    def check_source_budget(self):
        if self.source_bytes > settings.docx_max_source_bytes:
            raise DocxParseError('DOCX 来源结构大小超过安全上限，请拆分教材')

    def account_block(self, block):
        # Count the JSON expansion at each block before building the entire source.
        # Nested child blocks were already counted; table cells only add structure.
        shallow = {**block, 'content': {**block['content']}}
        if 'cells' in shallow['content']:
            shallow['content']['cells'] = [{**c, 'blocks': []} for c in shallow['content']['cells']]
        self.source_bytes += len(json.dumps(shallow, ensure_ascii=False).encode('utf-8')) + 8
        self.check_source_budget()

    def style_chain(self, style_id):
        seen = set()
        while style_id and style_id not in seen and style_id in self.styles:
            seen.add(style_id)
            style = self.styles[style_id]
            yield style
            style_id = val(style, 'w:basedOn')

    def properties(self, node):
        props = node.find(qn('w:pPr'))
        style_id = val(props, 'w:pStyle')
        chain = list(self.style_chain(style_id))
        return [p for p in [props] + [s.find(qn('w:pPr')) for s in chain] if p is not None], chain

    def list_info(self, props, styles, location):
        num_id = level = None
        for prop in props:
            num = prop.find(qn('w:numPr'))
            if num is not None:
                if num_id is None: num_id = val(num, 'w:numId')
                if level is None: level = val(num, 'w:ilvl')
        if not num_id or num_id == '0':
            return None
        ilvl = max(0, min(integer(level), 8))
        num = self.nums.get(num_id)
        abstract = self.abstracts.get(val(num, 'w:abstractNumId'))
        definition = None
        if abstract is not None:
            definition = next((n for n in abstract if n.tag == qn('w:lvl') and n.get(qn('w:ilvl')) == str(ilvl)), None)
        override = None
        if num is not None:
            override = next((n for n in num if n.tag == qn('w:lvlOverride') and n.get(qn('w:ilvl')) == str(ilvl)), None)
        if override is not None and override.find(qn('w:lvl')) is not None:
            definition = override.find(qn('w:lvl'))
        fmt = val(definition, 'w:numFmt', 'unknown')
        start = integer(val(override, 'w:startOverride', val(definition, 'w:start', '1')), 1)
        pattern = val(definition, 'w:lvlText', '')
        restart = val(definition, 'w:lvlRestart')
        key = (num_id, ilvl)
        number = self.counters.get(key, start - 1) + 1
        self.counters[key] = number
        for other in list(self.counters):
            if other[0] == num_id and other[1] > ilvl:
                # Default OOXML restart: a higher-level item restarts lower levels.
                del self.counters[other]
        display_level = ilvl
        # Word built-in List Bullet 2/3 use independent single-level definitions.
        # Preserve their visual nesting but expose original ilvl separately.
        for style in styles:
            name = val(style, 'w:name', '')
            match = re.fullmatch(r'list (?:bullet|number) (\d+)', name, re.I)
            if match:
                style_level = integer(match[1], 10) - 1
                if not 0 <= style_level <= 8:
                    self.warn('列表层级超出 Word 常规范围，仅按最多九级预览', location)
                display_level = max(display_level, min(8, max(0, style_level)))
                break
        ordered = fmt != 'bullet'
        marker = pattern if not ordered else (pattern.replace('%1', str(number)) if ilvl == 0 and fmt == 'decimal' else '')
        if ordered and (fmt != 'decimal' or re.search(r'%[1-9]', marker) or restart is not None or ilvl > 0):
            marker = f'{number}.'
            self.warn('复杂列表编号仅提供顺序值；原格式、级别和重启定义已保留，不保证与 Word 显示编号相同', location)
        return {'ordered': ordered, 'level': display_level, 'number': number, 'num_id': num_id,
                'original_level': ilvl, 'format': fmt, 'start': start, 'restart': restart,
                'pattern': pattern, 'marker': marker or (f'{number}.' if ordered else '•')}

    def new_block(self, kind, location, order):
        self.count += 1
        if self.count > settings.docx_max_blocks:
            raise DocxParseError('DOCX 内容块超过安全上限')
        return {'id': f'b{self.count}', 'content_type': kind, 'content': {},
                'hierarchy': list(self.hierarchy), 'order_index': order,
                'source_location': location, 'material_refs': [], 'metadata': {}}

    def run_format(self, node, para_styles):
        rp = node.find(qn('w:rPr'))
        style_id = val(rp, 'w:rStyle')
        props = [rp] + [s.find(qn('w:rPr')) for s in self.style_chain(style_id)] + [s.find(qn('w:rPr')) for s in para_styles]
        result = {}
        for name, tag in [('bold','w:b'), ('italic','w:i'), ('underline','w:u')]:
            for prop in props:
                child = prop.find(qn(tag)) if prop is not None else None
                if child is not None:
                    result[name] = child.get(qn('w:val'), 'true') not in ('0','false','off','none')
                    break
        return result

    def image(self, node, location):
        # Signature validation is shared with the existing media library, imported
        # lazily to avoid the materials -> parser -> library -> materials cycle.
        from .material_library import ALLOWED
        rel_id = node.get(qn('r:embed')) or node.get(qn('r:link')) or node.get(qn('r:id'))
        rel = self.rels.get(rel_id)
        if rel is None or rel.get('TargetMode') == 'External':
            self.warn('外部图片未下载或图片关系缺失', location)
            return {'generated': True, 'text': '[图片不可用：未下载外部资源或关系缺失]'}
        if not rel.get('Type', '').endswith('/image'):
            self.warn('非图片关系未作为图片加载', location)
            return {'generated': True, 'text': '[图片不可用：关系类型不匹配]'}
        target = relation_target(PART, rel.get('Target',''))
        data = self.entries[target]
        suffix = Path(target).suffix.lower()
        spec = ALLOWED.get(suffix)
        if not spec or spec[0] != 'image' or not spec[2](data[:4096]):
            self.warn('图片格式不支持或内容损坏（仅支持 PNG/JPEG/GIF/WebP），原文件仍保留', location)
            return {'generated': True, 'text': '[图片不可用：格式不支持或损坏]'}
        caption = '教材图片（未进行图像识别）'
        for ancestor in node.iterancestors():
            if ancestor.tag in (f'{{{WP}}}inline', f'{{{WP}}}anchor'):
                doc_pr = ancestor.find(f'{{{WP}}}docPr')
                if doc_pr is not None:
                    caption = (doc_pr.get('descr') or doc_pr.get('title') or caption)[:1000]
                break
        key = hashlib.sha256(data).hexdigest()
        asset = self.assets.setdefault(key, {'key': key, 'data': data, 'filename': Path(target).name,
                                             'caption': caption, 'locations': []})
        asset['locations'].append(dict(location))
        return {'text': caption, 'image_key': key}

    def inline(self, paragraph, location, styles):
        runs = []
        run_index = 0
        def visit(node, fmt=None, href=None):
            nonlocal run_index
            fmt = fmt or {}
            tag = node.tag
            if not isinstance(tag, str): return
            if tag in (qn('w:pPr'), qn('w:rPr')): return
            if tag == '{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent':
                # Only one representation, never both Choice and Fallback.
                fallback = node.find('{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback')
                branch = fallback if fallback is not None else next(iter(node), None)
                self.warn('兼容性替代内容仅提取一个表示，未还原全部布局', location)
                if branch is not None: visit(branch, fmt, href)
                return
            if tag == qn('w:r'):
                run_index += 1
                fmt = self.run_format(node, styles)
            elif tag == qn('w:hyperlink'):
                rel = self.rels.get(node.get(qn('r:id')))
                target = rel.get('Target','') if rel is not None else ''
                try:
                    url = urlsplit(target)
                    safe = (url.scheme.lower() in ('http','https') and bool(url.netloc)) or (url.scheme.lower() == 'mailto' and bool(url.path))
                except ValueError:
                    safe = False
                if safe and not any(ord(c) < 32 for c in target): href = target
                else: self.warn('不支持或不安全的超链接已降级为文本', location)
            elif tag in (qn('w:t'), qn('w:delText')):
                runs.append({'text': node.text or '', **fmt, **({'href':href} if href else {})})
                return
            elif tag in (qn('w:noBreakHyphen'), qn('w:softHyphen')):
                runs.append({'text': '‑' if tag == qn('w:noBreakHyphen') else '­', **fmt})
                return
            elif tag == qn('w:sym'):
                self.warn('特殊字体符号未可靠映射，保留符号代码供追溯', location)
                runs.append({'text': '[符号：' + (node.get(qn('w:font'), '')[:80]) + ' / ' + node.get(qn('w:char'), '')[:16] + ']',
                             'generated': True, **fmt})
                return
            elif tag in (qn('w:tab'), qn('w:br'), qn('w:cr')):
                runs.append({'text': '\t' if tag == qn('w:tab') else '\n', **fmt})
                return
            elif tag in (f'{{{M}}}oMath', f'{{{M}}}oMathPara'):
                text = ''.join(node.itertext())
                runs.append({'text': text, **fmt})
                self.warn('公式仅提取可见文字，未可靠转换为数学语义', location)
                return
            elif tag in (f'{{{A}}}blip', '{urn:schemas-microsoft-com:vml}imagedata'):
                runs.append({**self.image(node, {**location, 'run_index': run_index}), **fmt})
                return
            elif tag == f'{{{A}}}graphicData' and node.get('uri', '') != 'http://schemas.openxmlformats.org/drawingml/2006/picture':
                self.warn('图表、SmartArt 或复杂绘图未可靠解析，不推测图示内容', location)
                runs.append({'text': '[复杂图表/绘图：未完整解析]', 'generated': True})
            elif tag == qn('w:txbxContent'):
                self.warn('文本框文字按存储顺序展开，未还原页面位置', location)
            elif tag == f'{{{WP}}}anchor':
                self.warn('浮动图片按锚点顺序展示，未还原页面坐标和环绕布局', location)
            elif tag in (qn('w:object'), qn('w:pict')):
                self.warn('嵌入对象/旧式绘图不能可靠解析；仅保留可提取文字或预览图', location)
                runs.append({'text':'[嵌入对象：未完整解析]', 'generated': True})
            elif tag in (qn('w:del'), qn('w:moveFrom')):
                self.warn('修订删除内容未纳入正文，保留在原文件', location)
                return
            elif tag in (qn('w:instrText'), qn('w:fldChar')):
                self.warn('域仅保留已存储的显示文本，不执行或更新域', location)
                return
            elif tag in (qn('w:footnoteReference'), qn('w:endnoteReference'), qn('w:commentReference')):
                self.warn('脚注、尾注或批注未展开，保留在原文件', location)
                runs.append({'text':'[附注未展开]', 'generated': True})
                return
            for child in node:
                visit(child, fmt, href)
        visit(paragraph)
        return runs

    def paragraph(self, node, order, parent_location):
        self.paragraph_count += 1
        location = {**parent_location, 'paragraph_index': self.paragraph_count}
        block = self.new_block('paragraph', location, order)
        props, styles = self.properties(node)
        names = [val(style, 'w:name','').lower() for style in styles]
        title = any(name == 'title' for name in names)
        level = 0
        explicit_outline = False
        for prop in props:
            outline = val(prop, 'w:outlineLvl')
            if outline is not None:
                explicit_outline = True
                level = integer(outline, 9) + 1
                level = level if 1 <= level <= 9 else 0
                break
        if not level and not explicit_outline:
            for name in names:
                match = re.fullmatch(r'heading\s*(\d)', name)
                if match: level = int(match[1]); break
        runs = self.inline(node, location, styles)
        text = ''.join(r['text'] for r in runs if not r.get('image_key'))
        block['content'] = {'text': text, 'runs': runs}
        if title or level:
            block['content_type'] = 'heading'
            block['metadata'] = {'heading_level': level or 1, 'is_title': title}
            if not title and 'table_index' not in parent_location:
                self.hierarchy = [h for h in self.hierarchy if h['level'] < level]
                self.hierarchy.append({'id':block['id'],'level':level,'title':text})
                block['hierarchy'] = list(self.hierarchy)
        else:
            listing = self.list_info(props, styles, location)
            if listing:
                block['content_type'] = 'list_item'
                block['metadata']['list'] = listing
        return block

    def table_children(self, parent, expected, location, depth=0):
        if depth > 32: raise DocxParseError('DOCX 表格嵌套层级超过安全上限')
        for child in parent:
            if child.tag == expected:
                yield child
            elif child.tag in (qn('w:sdt'), qn('w:sdtContent'), qn('w:customXml'), qn('w:ins')):
                self.warn('表格内容控件按存储顺序展开，不执行动态功能', location)
                inner = child.find(qn('w:sdtContent')) if child.tag == qn('w:sdt') else child
                if inner is not None: yield from self.table_children(inner, expected, location, depth+1)
            elif child.tag not in (qn('w:tblPr'), qn('w:tblGrid'), qn('w:trPr')):
                self.warn('表格包含未支持结构或修订，保留在原文件', location)

    def table(self, node, order, parent_location, depth):
        self.table_count += 1
        location = {**parent_location, 'table_index':self.table_count}
        location.pop('paragraph_index', None)
        block = self.new_block('table', location, order)
        grid = node.find(qn('w:tblGrid'))
        columns = len(grid) if grid is not None else 0
        rows = list(self.table_children(node, qn('w:tr'), location))
        # The preview fills omitted cells. Bound expanded grid area across all
        # tables, not just the number of physically stored OOXML cells.
        if columns * len(rows) > settings.docx_max_blocks:
            raise DocxParseError('DOCX 表格展开网格超过安全上限')
        cells = []
        previous = {}
        for ri, row in enumerate(rows, 1):
            row_props = row.find(qn('w:trPr'))
            before = integer(val(row_props, 'w:gridBefore', '0'), -1)
            after = integer(val(row_props, 'w:gridAfter', '0'), -1)
            if before < 0 or after < 0:
                raise DocxParseError('DOCX 表格省略列位置无效')
            column = before + 1
            current = {}
            for cell in self.table_children(row, qn('w:tc'), location):
                cp = cell.find(qn('w:tcPr'))
                span = integer(val(cp, 'w:gridSpan', '1'), -1)
                if span < 1:
                    raise DocxParseError('DOCX 表格合并列数无效')
                if column + span > settings.docx_max_blocks or len(cells) >= settings.docx_max_blocks:
                    raise DocxParseError('DOCX 表格内容块或列数超过安全上限')
                vm = cp.find(qn('w:vMerge')) if cp is not None else None
                continuing = vm is not None and vm.get(qn('w:val'),'continue') != 'restart'
                above = previous.get(column)
                if continuing and above and above['col_span'] == span:
                    above['row_span'] += 1
                    current[column] = above
                    children = self.blocks(cell, {**location,'row':ri,'column':column}, depth + 1)
                    if any(b['content'].get('text', '').strip() or b['content'].get('cells')
                           or any(r.get('image_key') for r in b['content'].get('runs', [])) for b in children):
                        self.warn('纵向合并续单元格含额外内容，附在合并单元格并保留原始位置', location)
                    above['blocks'].extend(children)
                else:
                    if continuing: self.warn('表格纵向合并缺少匹配起点，按独立单元格保留', location)
                    value = {'row':ri,'column':column,'row_span':1,'col_span':span,
                             'blocks':self.blocks(cell, {**location,'row':ri,'column':column}, depth + 1)}
                    cells.append(value)
                    if vm is not None: current[column] = value
                column += span
            columns = max(columns, column - 1 + after)
            if columns > settings.docx_max_blocks or columns * len(rows) > settings.docx_max_blocks:
                raise DocxParseError('DOCX 表格展开网格超过安全上限')
            previous = current
        self.table_grid_cells += columns * len(rows)
        if self.table_grid_cells > settings.docx_max_blocks:
            raise DocxParseError('DOCX 表格展开网格总量超过安全上限')
        block['content'] = {'rows':len(rows),'columns':columns,'cells':cells}
        return block

    def blocks(self, parent, location, depth=0):
        if depth > 32:
            raise DocxParseError('DOCX 内容嵌套层级超过安全上限')
        result = []
        for child in parent:
            if child.tag == qn('w:p'):
                block = self.paragraph(child, len(result), location)
                self.account_block(block)
                result.append(block)
            elif child.tag == qn('w:tbl'):
                block = self.table(child, len(result), location, depth)
                self.account_block(block)
                result.append(block)
            elif child.tag in (qn('w:sectPr'),qn('w:tcPr'),qn('w:tblPr'),qn('w:tblGrid')):
                continue
            elif child.tag in (qn('w:sdt'),qn('w:sdtContent'),qn('w:customXml'),qn('w:ins')):
                self.warn('内容控件或修订按存储顺序展开，不执行动态功能', location)
                if child.tag == qn('w:sdt'):
                    child = child.find(qn('w:sdtContent'))
                if child is not None: result.extend(self.blocks(child,location,depth+1))
            else:
                self.warn('正文包含未支持结构，保留在原文件，不能保证完整提取', location)
        for i, block in enumerate(result): block['order_index'] = i
        return result


def parse_docx(path: Path, fallback_title: str):
    entries, xml = read_package(path)
    root = xml[PART]
    if root.tag != qn('w:document') or root.find(qn('w:body')) is None:
        raise DocxParseError('DOCX 正文结构无效；仅支持常规 Word OOXML 文档')
    extractor = Extractor(entries, xml)
    blocks = extractor.blocks(root.find(qn('w:body')), {'part':PART})
    for name in entries:
        if re.fullmatch(r'word/(header|footer)\d+\.xml', name):
            extractor.warn('页眉/页脚未纳入正文，保留在原文件')
        elif re.fullmatch(r'word/(footnotes|endnotes|comments)\.xml', name):
            extractor.warn('脚注、尾注或批注未展开，保留在原文件')
    if not any(b['metadata'].get('heading_level') and not b['metadata'].get('is_title') for b in blocks):
        extractor.warn('未发现章节标题，正文按原顺序放入“全文”；请确认目录后再学习')
    source = {'schema_version':1,'parser_version':'docx-v1','document_id':uuid4().hex,
              'source_type':'docx','source_name':path.name,'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
              'blocks':blocks,'point_sources':{},'warnings':extractor.warnings}
    return project_document(source, list(extractor.assets.values()), fallback_title)

