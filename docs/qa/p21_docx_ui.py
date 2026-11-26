"""P2.1 real-server DOCX browser contract; never starts/downloads services or browsers.

Run with apps/api/.venv/Scripts/python.exe docs/qa/p21_docx_ui.py.
P21_WEB_URL (default http://127.0.0.1:5271) must proxy to the isolated API.
P21_API_URL (default http://127.0.0.1:8271; /api/v1 suffix also accepted).
P21_CHROMIUM_EXECUTABLE overrides the installed Chromium 1234 fallback.
P21_OUTPUT_DIR optionally selects evidence output (default: a new temp directory).
Only courses uploaded by this invocation are deleted, including on assertion failure.
--fixture-check validates the in-memory synthetic fixture, NOT browser integration.
--error-audit-check validates exact expected-error accounting without a browser.
Only missing-material 404 and one-shot source 503 are mocked; uploads use real API.
"""
from __future__ import annotations

import argparse
import base64
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Inches

ROOT = Path(__file__).resolve().parents[2]
MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAFgwJ/lK3Q6wAAAABJRU5ErkJggg==')


def link(paragraph, text, href):
    node = OxmlElement('w:hyperlink')
    node.set(qn('r:id'), paragraph.part.relate_to(href, RT.HYPERLINK, is_external=True))
    run, value = OxmlElement('w:r'), OxmlElement('w:t')
    value.text = text
    run.append(value)
    node.append(run)
    paragraph._p.append(node)


def synthetic_docx() -> bytes:
    doc = Document()
    doc.add_heading('P21 前端合成教材', 0)
    doc.add_heading('结构验证', 1)
    doc.add_heading('格式与结构', 2)
    p = doc.add_paragraph('格式段 ')
    p.add_run('粗体').bold = True
    p.add_run('斜体').italic = True
    p.add_run('下划线').underline = True
    link(p, '官方文档', 'https://www.python.org/')
    link(p, '邮件链接', 'mailto:p21@example.invalid')
    link(p, '不安全链接', 'javascript:alert(1)')
    p.add_run(' Ω 🚀 <script>alert(1)</script>')
    doc.add_paragraph('第一步', style='List Number')
    doc.add_paragraph('第二步', style='List Number')
    doc.add_paragraph('无序项目', style='List Bullet')
    doc.add_paragraph('嵌套项目', style='List Bullet 2')
    table = doc.add_table(rows=3, cols=3)
    for row_index, row in enumerate(table.rows):
        for column, cell in enumerate(row.cells):
            cell.text = f'R{row_index + 1}C{column + 1}'
    table.cell(0, 0).merge(table.cell(0, 1)).text = '横合并'
    table.cell(1, 0).merge(table.cell(2, 0)).text = '纵合并'
    table.cell(2, 2).add_table(rows=1, cols=1).cell(0, 0).text = '嵌套表内容'
    # Sparse coordinates: leading/trailing omitted cells and a 2x2 span carried
    # into the next row. Real parser coordinates must survive native HTML layout.
    sparse = doc.add_table(rows=3, cols=4)
    sparse.cell(0, 1).merge(sparse.cell(1, 2)).text = '坐标合并'
    sparse.cell(0, 3).text = '首行右侧'
    sparse.cell(1, 3).text = '次行右侧'
    sparse.cell(2, 2).text = '末行第三列'
    for index, row in enumerate(sparse.rows):
        cells = list(row._tr.tc_lst)
        before, after = (1, 0) if index < 2 else (2, 1)
        for cell in cells[:before] + (cells[-after:] if after else []):
            row._tr.remove(cell)
        for tag, value in [('gridBefore', before), ('gridAfter', after)]:
            if value:
                omitted = OxmlElement(f'w:{tag}')
                omitted.set(qn('w:val'), str(value))
                row._tr.get_or_add_trPr().append(omitted)
    p = doc.add_paragraph('图前')
    p.add_run().add_picture(BytesIO(PNG), width=Inches(0.4))
    p.add_run('图后')
    for index in range(110):
        doc.add_paragraph(f'分页正文 {index + 1:03d}')
    doc.add_heading('第二知识点', 2)
    doc.add_paragraph('第二知识点独立正文')
    doc.add_heading('深层标题', 6)
    doc.add_paragraph('最终段落')
    doc.sections[0].header.paragraphs[0].text = '页眉不属于正文，必须提示边界'
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def payload(response):
    assert response.ok, f'{response.status} {response.url}: {response.text()[:500]}'
    result = response.json()
    assert result.get('code') == 0, result
    return result['data']


def run_browser(fixture: bytes):
    from playwright.sync_api import expect, sync_playwright

    web = os.environ.get('P21_WEB_URL', 'http://127.0.0.1:5271').rstrip('/')
    api = os.environ.get('P21_API_URL', 'http://127.0.0.1:8271').rstrip('/')
    if not api.endswith('/api/v1'):
        api += '/api/v1'
    output = Path(os.environ.get('P21_OUTPUT_DIR') or tempfile.mkdtemp(prefix='p21-docx-ui-'))
    output.mkdir(parents=True, exist_ok=True)
    result = {'web': web, 'api': api, 'checks': [], 'pageErrors': [], 'consoleErrors': [],
              'sourceRequests': [], 'externalImages': [], 'cleanupErrors': [], 'evidence': str(output),
              'httpErrors': [], 'expectedFailures': [], 'uploadPosts': [], 'consoleErrorsExpected': [], 'screenshots': []}
    created: set[int] = set()
    browser = None

    with sync_playwright() as playwright:
        request = playwright.request.new_context(timeout=30000)
        try:
            # Fail clearly before opening a browser if isolated services are unavailable.
            assert request.get(web).ok, f'Frontend not ready: {web}'
            assert request.get(f'{api}/health').ok, f'API not ready: {api}'
            executable = os.environ.get('P21_CHROMIUM_EXECUTABLE')
            installed = Path(os.environ.get('LOCALAPPDATA', '')) / 'ms-playwright/chromium-1234/chrome-win64/chrome.exe'
            if not executable and installed.is_file():
                executable = str(installed)
            browser = playwright.chromium.launch(headless=True, **({'executable_path': executable} if executable else {}))
            result['browser'] = {'version': browser.version, 'executable': executable or 'Playwright default', 'headless': True}
            page = browser.new_page(viewport={'width': 1440, 'height': 1000}, device_scale_factor=1)
            page.set_default_timeout(20000)
            page.on('pageerror', lambda error: result['pageErrors'].append(str(error)))
            page.on('console', lambda message: result['consoleErrors'].append({'text': message.text, 'location': message.location}) if message.type == 'error' else None)
            page.on('response', lambda response: result['httpErrors'].append({'url': response.url, 'status': response.status, 'method': response.request.method}) if response.status >= 400 else None)
            origins = {urlsplit(web).netloc, urlsplit(api).netloc}

            def observe_request(req):
                if req.method == 'POST' and urlsplit(req.url).path.endswith('/courses/upload'):
                    result['uploadPosts'].append(req.url)
                if '/source-document?' in req.url:
                    result['sourceRequests'].append(req.url)
                if req.resource_type == 'image' and urlsplit(req.url).netloc not in origins:
                    result['externalImages'].append(req.url)
            page.on('request', observe_request)

            def ready_source():
                source = page.get_by_test_id('source-document-preview')
                expect(source).to_be_visible()
                expect(source).to_have_attribute('aria-busy', 'false')
                expect(source.locator('.source-error')).to_have_count(0)
                return source

            def upload(name, data, mime=MIME):
                page.goto(f'{web}/courses/import', wait_until='networkidle')
                with page.expect_response(lambda res: res.request.method == 'POST' and urlsplit(res.url).path.endswith('/courses/upload')) as response:
                    page.locator('input[type=file]').set_input_files({'name': name, 'mimeType': mime, 'buffer': data})
                course = payload(response.value)
                created.add(course['id'])
                expect(page.locator('.preview-meta')).to_contain_text(name)
                return course

            def snapshot(course_id, point_id=None):
                query = f'pointId={point_id}&' if point_id else ''
                blocks, offset = [], 0
                while True:
                    data = payload(request.get(f'{api}/courses/{course_id}/source-document?{query}offset={offset}&limit=200'))
                    blocks.extend(data['blocks'])
                    if len(blocks) >= data['total']:
                        return blocks
                    assert data['blocks'], 'Pagination made no progress'
                    offset += len(data['blocks'])

            def screenshot(name):
                page.screenshot(path=str(output / f'{name}.png'))
                result['screenshots'].append(f'{name}.png')

            # Real frontend validation: no network interception and no upload POST.
            page.goto(f'{web}/courses/import', wait_until='networkidle')
            for extension in ('doc', 'docm'):
                before = len(result['uploadPosts'])
                page.locator('input[type=file]').set_input_files({'name': f'rejected.{extension}', 'mimeType': 'application/octet-stream', 'buffer': fixture})
                expect(page.locator('.upload-error')).to_contain_text(f'不支持的文件类型 .{extension}')
                expect(page.get_by_test_id('source-document-preview')).to_have_count(0)
                page.wait_for_load_state('networkidle')
                assert len(result['uploadPosts']) == before, f'.{extension} caused an upload POST'
                screenshot(f'00-rejected-{extension}')
                result['checks'].append(f'Real .{extension} frontend rejection; zero upload POST')

            # Real backend rejection, not a mocked response.
            with page.expect_response(lambda res: res.request.method == 'POST' and urlsplit(res.url).path.endswith('/courses/upload')) as invalid:
                page.locator('input[type=file]').set_input_files({'name': 'corrupt.docx', 'mimeType': MIME, 'buffer': b'PK\x03\x04Truncated DOCX ZIP package without a central directory.'})
            invalid_response = invalid.value
            assert invalid_response.status == 422, invalid_response.text()
            invalid_payload = invalid_response.json()
            assert invalid_payload['code'] != 0 and invalid_payload['message']
            result['expectedFailures'].append({'url': invalid_response.url, 'status': 422, 'method': 'POST', 'kind': 'real corrupt DOCX rejection'})
            expect(page.locator('.upload-error')).to_contain_text(invalid_payload['message'])
            expect(page.get_by_test_id('source-document-preview')).to_have_count(0)
            screenshot('00-corrupt-docx-422')
            result['checks'].append('Real corrupt .docx API 422 is shown verbatim in the upload error')

            course = upload('p21-ui-synthetic.docx', fixture)
            course_id = course['id']
            assert payload(request.get(f'{api}/courses/{course_id}'))['title'] == course['title'], 'Web proxy and API URL target different servers'
            source = ready_source()
            expect(source.locator('.source-summary')).to_contain_text('DOCX')
            expect(source.locator('strong').filter(has_text='粗体')).to_have_text('粗体')
            source.locator('strong').filter(has_text='粗体').scroll_into_view_if_needed()
            screenshot('01-formatting-and-lists')
            expect(source.locator('em')).to_contain_text('斜体')
            expect(source.locator('u')).to_contain_text('下划线')
            expect(source.get_by_role('link', name='官方文档')).to_have_attribute('href', 'https://www.python.org/')
            expect(source.get_by_role('link', name='邮件链接')).to_have_attribute('href', 'mailto:p21@example.invalid')
            expect(source.locator('a[href^="javascript:"], script')).to_have_count(0)
            expect(source).to_contain_text('<script>alert(1)</script>')
            expect(source.locator('ol.source-list').first).to_be_visible()
            expect(source.locator('ul.source-list').first).to_be_visible()
            expect(source.locator('td[colspan="2"]').first).to_contain_text('横合并')
            expect(source.locator('td[rowspan="2"]').first).to_contain_text('纵合并')
            expect(source.locator('table table')).to_contain_text('嵌套表内容')
            expect(source.locator('.source-warnings')).to_be_visible()
            sparse_table = source.locator('table').filter(has_text='坐标合并')
            expect(sparse_table).to_have_count(1)
            cells = sparse_table.evaluate("table => Array.from(table.rows, row => Array.from(row.cells, cell => [cell.dataset.sourceCell, cell.rowSpan, cell.colSpan]))")
            assert cells == [
                [['1:1', 1, 1], ['1:2', 2, 2], ['1:4', 1, 1]],
                [['2:1', 1, 1], ['2:4', 1, 1]],
                [['3:1', 1, 1], ['3:2', 1, 1], ['3:3', 1, 1], ['3:4', 1, 1]],
            ], cells
            expect(sparse_table.locator('[data-source-cell="1:1"]')).to_have_text('')
            expect(sparse_table.locator('[data-source-cell="3:4"]')).to_have_text('')
            expect(sparse_table.locator('[data-source-cell="2:4"]')).to_contain_text('次行右侧')
            sparse_table.screenshot(path=str(output / '01-sparse-table-coordinates.png'))
            result['screenshots'].append('01-sparse-table-coordinates.png')
            result['checks'].append('Real sparse table gridBefore/gridAfter placeholders plus prior rowspan/colspan coverage; no duplicated merge')
            image = source.locator('img').first
            image.scroll_into_view_if_needed()
            expect(image).to_be_visible()
            page.wait_for_function('(img) => img.complete && img.naturalWidth > 0', arg=image.element_handle())
            assert re.search(rf'/courses/{course_id}/materials/\d+/content$', image.get_attribute('src'))
            assert image.evaluate("img => { const run=img.closest('.source-run'); return run.previousElementSibling.textContent.includes('图前') && run.nextElementSibling.textContent.includes('图后'); }")
            screenshot('01-import-source')
            result['checks'].append('DOCX import, formatting, links, escaping, merged/nested tables, lists, safe inline image, warnings')

            source.locator('.btn-next').click()
            source = ready_source()
            expect(source.locator('.source-pagination')).to_contain_text('101–')
            expect(source.locator('h6')).to_contain_text('深层标题')
            screenshot('02-import-page-two')
            points = [point for chapter in course['chapters'] for point in chapter['knowledgePoints']]
            first = next(point for point in points if point['title'] == '格式与结构')
            second = next(point for point in points if point['title'] == '第二知识点')
            original = snapshot(course_id, first['id'])
            assert len(original) > 100
            page.get_by_role('button', name='确认创建课程', exact=True).click()
            page.wait_for_url(re.compile(rf'/courses/{course_id}(?:\?.*)?$'))
            page.wait_for_load_state('networkidle')
            page.locator('.point-main').filter(has=page.get_by_text(first['title'], exact=True)).click()
            page.get_by_role('tab', name='源文档（只读）', exact=True).click()
            source = ready_source()
            expect(source).to_contain_text('格式段')
            source.locator('.btn-next').click()
            expect(ready_source().locator('.source-pagination')).to_contain_text('101–')
            page.locator('.point-main').filter(has=page.get_by_text(second['title'], exact=True)).click()
            source = ready_source()
            expect(source).to_contain_text('第二知识点独立正文')
            expect(source).not_to_contain_text('分页正文')
            query = parse_qs(urlsplit(result['sourceRequests'][-1]).query)
            assert query == {'pointId': [str(second['id'])], 'offset': ['0'], 'limit': ['100']}, query
            screenshot('03-point-reset')
            result['checks'].append('100-block pagination, heading level 6, per-point mapping and point-change offset reset')

            page.locator('.point-main').filter(has=page.get_by_text(first['title'], exact=True)).click()
            expect(ready_source()).to_contain_text('格式段')
            page.get_by_role('button', name='编辑内容', exact=True).click()
            dialog = page.get_by_role('dialog', name='编辑知识点', exact=True)
            dialog.locator('input:not([disabled])').fill('仅修改知识点标题')
            expect(dialog.locator('.content-input textarea')).to_have_value(re.compile('格式段'))
            dialog.locator('.content-input textarea').fill('仅修改知识点正文；来源必须保持不变。')
            dialog.get_by_role('button', name='保存', exact=True).click()
            expect(dialog).not_to_be_visible()
            expect(page.locator('.reader-title')).to_have_text('仅修改知识点标题')
            source = ready_source()
            source.get_by_role('button', name='刷新来源', exact=True).click()
            expect(ready_source()).to_contain_text('格式与结构')
            assert snapshot(course_id, first['id']) == original, 'Editable point mutated immutable source blocks'
            page.get_by_role('tab', name='知识点正文', exact=True).click()
            expect(page.locator('.reader-body')).to_contain_text('仅修改知识点正文')
            result['checks'].append('Actual point editor saves title/body without changing source snapshot')
            assert not result['pageErrors'], result['pageErrors']

            # Controlled 404 only for source material metadata; no course data is removed.
            material_route = re.compile(rf'.*/api/v1/courses/{course_id}/materials/\d+$')
            def missing_material(route):
                result['expectedFailures'].append({'url': route.request.url, 'status': 404, 'method': 'GET', 'kind': 'mocked missing-material failure'})
                route.fulfill(status=404, content_type='application/json', body=json.dumps({'code': 1001, 'message': 'QA missing material', 'data': None}))
            page.route(material_route, missing_material)
            page.get_by_role('tab', name='源文档（只读）', exact=True).click()
            source = ready_source()
            expect(source.locator('.source-image-missing')).to_be_visible()
            expect(source.locator('img')).to_have_count(0)
            screenshot('04-missing-image')
            page.unroute(material_route)
            result['checks'].append('MOCKED missing-material 404 displays placeholder without guessed image URL')
            # Source failure is explicitly mocked once; retry uses the real API.
            source_route = re.compile(rf'.*/api/v1/courses/{course_id}/source-document\?.*')
            def unavailable_source(route):
                result['expectedFailures'].append({'url': route.request.url, 'status': 503, 'method': 'GET', 'kind': 'mocked one-shot source failure'})
                route.fulfill(status=503, content_type='application/json', body=json.dumps({'code': 1503, 'message': 'QA source temporarily unavailable', 'data': None}))
            page.route(source_route, unavailable_source, times=1)
            page.get_by_test_id('source-document-preview').get_by_role('button', name='刷新来源', exact=True).click()
            expect(page.locator('.source-error')).to_contain_text('QA source temporarily unavailable')
            screenshot('05-mocked-source-503')
            with page.expect_response(lambda response: '/source-document?' in response.url and response.status == 200):
                page.locator('.source-error').get_by_role('button', name='重试', exact=True).click()
            source = ready_source()
            expect(source).to_contain_text('格式段')
            expect(source.locator('.source-image-missing')).to_have_count(0)
            source.locator('strong').filter(has_text='粗体').scroll_into_view_if_needed()
            screenshot('06-source-retry-real-api')
            result['checks'].append('MOCKED source 503 shown; retry succeeds through real backend 200')

            # The three shared synthetic fixtures are read only, never regenerated here.
            for name, expected_text in [('01-basic.docx', 'Python 基础教材'), ('02-lists-tables-images.docx', '嵌套表内容'), ('03-layout-boundaries.docx', '末尾文字')]:
                data = (ROOT / 'docs/qa/fixtures/docx' / name).read_bytes()
                upload(name, data)
                source = ready_source()
                expect(source).to_contain_text(expected_text)
                if name == '01-basic.docx':
                    expect(source).to_contain_text('章节介绍不能丢失')
                    expect(source).to_contain_text('Ω')
                if name == '03-layout-boundaries.docx':
                    expect(source.locator('.source-warnings')).to_be_visible()
                source.locator('.source-preview-head').scroll_into_view_if_needed()
                screenshot(name.removesuffix('.docx'))
                result['checks'].append(f'Real upload and source preview: {name}')

            markdown = upload('p21-ui-legacy.md', '# 旧格式教材\n\n## 章节\n\n### 知识点\n\n原正文仍可阅读。'.encode(), 'text/markdown')
            expect(page.locator('.preview-meta')).to_contain_text('Markdown')
            page.get_by_role('button', name='确认创建课程', exact=True).click()
            page.wait_for_url(re.compile(rf"/courses/{markdown['id']}(?:\?.*)?$"))
            page.get_by_role('tab', name='源文档（只读）', exact=True).click()
            expect(ready_source().get_by_test_id('source-unavailable')).to_be_visible()
            screenshot('07-legacy-unavailable')
            result['checks'].append('Non-DOCX/legacy available=false stays readable')
            page.wait_for_load_state('networkidle')
            assert not result['pageErrors'], result['pageErrors']
            # Chromium's automatic favicon request is not emitted to page.response.
            # Verify the pre-existing missing icon explicitly; keep it in evidence.
            favicon_url = f'{web}/favicon.ico'
            if any(error['location'].get('url') == favicon_url for error in result['consoleErrors']):
                favicon = request.get(favicon_url)
                assert favicon.status == 404, f'Unexpected favicon error: {favicon.status}'
                result['httpErrors'].append({'url': favicon_url, 'status': 404, 'method': 'GET'})
                result['expectedFailures'].append({'url': favicon_url, 'status': 404, 'method': 'GET', 'kind': 'verified existing missing favicon (outside DOCX scope)'})
            result['consoleErrorsExpected'], unexpected_http, unexpected_console = audit_errors(result['expectedFailures'], result['httpErrors'], result['consoleErrors'])
            result['unexpectedHttpErrors'] = unexpected_http
            result['unexpectedConsoleErrors'] = unexpected_console
            assert not unexpected_http, unexpected_http
            assert not unexpected_console, unexpected_console
            assert not result['externalImages'], result['externalImages']
            result['status'] = 'passed'
        except Exception as error:
            result['status'] = 'failed'
            result['error'] = str(error)
            if browser and browser.contexts and browser.contexts[0].pages:
                browser.contexts[0].pages[0].screenshot(path=str(output / 'failure.png'), full_page=True)
            raise
        finally:
            if browser:
                browser.close()
            for course_id in sorted(created):
                try:
                    response = request.delete(f'{api}/courses/{course_id}')
                    if not response.ok:
                        result['cleanupErrors'].append(f'{course_id}: {response.status}')
                except Exception as error:
                    result['cleanupErrors'].append(f'{course_id}: {error}')
            request.dispose()
            if result['cleanupErrors']:
                result['status'] = 'failed'
            (output / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
            print(json.dumps(result, ensure_ascii=False, indent=2))
    assert not result['cleanupErrors'], result['cleanupErrors']


def audit_errors(expected_failures, http_errors, console_errors):
    """Accept only observed expected responses, with one allowance per request."""
    from collections import Counter
    allowed = Counter((entry['url'], entry['status'], entry['method']) for entry in expected_failures)
    console_allowance = Counter()
    unexpected_http = []
    for error in http_errors:
        key = (error['url'], error['status'], error['method'])
        if allowed[key] > 0:
            allowed[key] -= 1
            console_allowance[key[:2]] += 1
        else:
            unexpected_http.append(error)
    expected_console, unexpected_console = [], []
    for error in console_errors:
        match = re.search(r'status of (\d+)', error['text'])
        key = (error['location'].get('url'), int(match[1]) if match else None)
        if error['text'].startswith('Failed to load resource:') and console_allowance[key] > 0:
            console_allowance[key] -= 1
            expected_console.append(error)
        else:
            unexpected_console.append(error)
    return expected_console, unexpected_http, unexpected_console


def error_audit_contract():
    expected = [{'url': 'http://127.0.0.1:1/api/materials/1', 'status': 404, 'method': 'GET'}]
    error = {'text': 'Failed to load resource: the server responded with a status of 404 (Not Found)', 'location': {'url': expected[0]['url']}}
    accepted, http, console = audit_errors(expected, expected, [error])
    assert accepted == [error] and not http and not console
    # A second failure at the same endpoint must not be swallowed by a set whitelist.
    _, http, console = audit_errors(expected, expected * 2, [error, error])
    assert len(http) == 1 and len(console) == 1
    unrelated = {'text': error['text'], 'location': {'url': 'http://127.0.0.1:1/unrelated'}}
    _, _, console = audit_errors(expected, expected, [error, unrelated])
    assert console == [unrelated]
    script_error = {'text': 'Application failed; status of 404', 'location': error['location']}
    _, _, console = audit_errors(expected, expected, [script_error])
    assert console == [script_error]


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--fixture-check', action='store_true')
    parser.add_argument('--error-audit-check', action='store_true')
    args = parser.parse_args()
    if args.error_audit_check:
        error_audit_contract()
        print('Error audit contract passed (exact URL/status/method/count; unrelated errors retained)')
        return
    fixture = synthetic_docx()
    if args.fixture_check:
        with ZipFile(BytesIO(fixture)) as archive:
            xml = archive.read('word/document.xml').decode('utf-8')
            assert xml.count('<w:p>') > 100
            assert '格式与结构' in xml and '&lt;script&gt;' in xml
            assert '图前' in xml and '图后' in xml and 'w:gridSpan' in xml and 'w:vMerge' in xml
            assert 'word/media/image1.png' in archive.namelist()
        print(json.dumps({'fixture': 'passed', 'bytes': len(fixture), 'browser': 'NOT RUN'}, ensure_ascii=False))
    else:
        run_browser(fixture)


if __name__ == '__main__':
    main()






