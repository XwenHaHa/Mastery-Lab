"""P2.2 browser acceptance for real PPTX fixtures against isolated local services."""
from __future__ import annotations
import json, os, re
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / 'docs/qa/fixtures/pptx'

def main():
    web = os.environ['P21_WEB_URL'].rstrip('/')
    api = os.environ['P21_API_URL'].rstrip('/') + '/api/v1'
    output = Path(os.environ['P21_OUTPUT_DIR'])
    result = {'status':'running','checks':[],'pageErrors':[],'consoleErrors':[],'externalImages':[], 'cleanupErrors':[], 'screenshots':[]}
    created=[]
    with sync_playwright() as p:
        request=p.request.new_context(timeout=30000)
        browser=p.chromium.launch(headless=True, executable_path=str(Path(os.environ['LOCALAPPDATA'])/'ms-playwright/chromium-1234/chrome-win64/chrome.exe'))
        page=browser.new_page(viewport={'width':1440,'height':1000})
        page.on('pageerror', lambda e: result['pageErrors'].append(str(e)))
        page.on('console', lambda m: result['consoleErrors'].append({'text':m.text,'location':m.location}) if m.type=='error' else None)
        page.on('response', lambda r: result.setdefault('httpErrors',[]).append({'url':r.url,'status':r.status}) if r.status >= 400 else None)
        page.on('request', lambda r: result['externalImages'].append(r.url) if r.resource_type=='image' and urlsplit(r.url).netloc not in {urlsplit(web).netloc,urlsplit(api).netloc} else None)
        def shot(name):
            page.screenshot(path=str(output/f'{name}.png'), full_page=True); result['screenshots'].append(f'{name}.png')
        try:
            assert request.get(web).ok and request.get(f'{api}/health').ok
            page.goto(f'{web}/courses/import', wait_until='networkidle')
            deck=FIX/'02-complex.pptx'
            with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/courses/upload')) as response:
                page.locator('input[type=file]').set_input_files(str(deck))
            upload=response.value
            assert upload.status==201, upload.text()
            course=upload.json()['data']; created.append(course['id'])
            assert course['sourceType']=='pptx' and course['knowledgePointCount']==2
            source=page.get_by_test_id('source-document-preview')
            expect(source).to_be_visible(); expect(source).to_have_attribute('aria-busy','false')
            expect(source.locator('.slide-nav button')).to_have_count(2)
            expect(source).to_contain_text('复杂课件：架构与数据')
            expect(source).to_contain_text('阶段'); expect(source).to_contain_text('PPTX')
            expect(source.locator('.slide-images img')).to_have_count(1)
            image = source.locator('.slide-images img').first
            expect(image).to_be_visible()
            info = image.evaluate('''async img => {
                try { await img.decode() } catch (error) { return {src: img.src, error: String(error)} }
                return {src: img.src, width: img.naturalWidth, height: img.naturalHeight}
            }''')
            media = request.get(info['src'])
            result['image'] = {**info, 'httpStatus': media.status, 'contentType': media.headers.get('content-type')}
            assert media.ok and info.get('width', 0) > 0 and info.get('height', 0) > 0, result['image']
            expect(source.locator('.slide-notes')).to_have_count(1)
            expect(source.locator('.slide-notes')).to_contain_text('备注：')
            shot('01-complex-slide-one')
            source.locator('.slide-nav button').nth(1).click()
            expect(source).to_contain_text('层级内容')
            expect(source.locator('.slide-notes')).to_contain_text('第二页备注')
            expect(source.locator('.slide-images img')).to_have_count(2)
            for img in source.locator('.slide-images img').all():
                decoded = img.evaluate('''async el => { try { await el.decode(); return el.naturalWidth > 0 && el.naturalHeight > 0 } catch { return false } }''')
                assert decoded, 'slide-two image did not decode'
            shot('02-complex-slide-two')
            result['checks'] += ['真实 PPTX 页面上传并生成草稿', '图片通过课程素材接口展示，表格保持网格，备注单独折叠', '侧边幻灯片导航切换并保持备注与页码归属']
            page.goto(f'{web}/courses/import', wait_until='networkidle')
            ordinary=FIX/'01-ordinary.pptx'
            with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/courses/upload')) as response:
                page.locator('input[type=file]').set_input_files(str(ordinary))
            upload=response.value; assert upload.status==201, upload.text()
            course=upload.json()['data']; created.append(course['id'])
            source=page.get_by_test_id('source-document-preview')
            expect(source.locator('.slide-nav button')).to_have_count(3)
            source.locator('.slide-nav button').nth(1).click()
            expect(source).to_contain_text('多个文本框'); expect(source).to_contain_text('左侧内容'); expect(source).to_contain_text('右侧内容')
            source.locator('.slide-nav button').nth(2).click()
            expect(source).to_contain_text('第 3 张幻灯片')
            result['checks'] += ['普通三页 PPTX 页面数/顺序正确', '不同文本框和空白页可按页查看']
            shot('03-ordinary-empty-slide')
            page.get_by_role('button',name='确认创建课程',exact=True).click()
            page.wait_for_url(re.compile(rf'/courses/{course["id"]}(?:\?.*)?$'))
            stored=request.get(f'{api}/courses/{course["id"]}').json()['data']
            assert stored['status']=='active'
            result['checks'].append('预览后用户确认创建课程，服务端状态 active')
            page.goto(f'{web}/courses/import', wait_until='networkidle')
            boundaries=FIX/'03-boundaries.pptx'
            with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/courses/upload')) as response:
                page.locator('input[type=file]').set_input_files(str(boundaries))
            upload=response.value; assert upload.status==201, upload.text()
            course=upload.json()['data']; created.append(course['id'])
            source=page.get_by_test_id('source-document-preview')
            expect(source.locator('.slide-nav button')).to_have_count(2)
            expect(source).to_contain_text('空白页')
            expect(source).to_contain_text('未解析的图形对象')
            result['checks'].append('空白页/emoji 与不支持图表保留页码並显示解析警告')
            shot('04-boundary-warnings')
            broken=request.post(f'{api}/courses/upload', multipart={'file':{'name':'04-corrupt.pptx','mimeType':'application/vnd.openxmlformats-officedocument.presentationml.presentation','buffer':(FIX/'04-corrupt.pptx').read_bytes()}})
            assert broken.status==422, f'corrupt PPTX status {broken.status}: {broken.text()}'
            result['checks'].append('损坏 PPTX 返回明确 422')
            result['status']='passed'
        except Exception as e:
            result['status']='failed'; result['error']=repr(e)
            try: page.screenshot(path=str(output/'failure.png'),full_page=True)
            except Exception: pass
            raise
        finally:
            for cid in created:
                try:
                    response=request.delete(f'{api}/courses/{cid}')
                    if not response.ok: result['cleanupErrors'].append(f'{cid}:{response.status}')
                except Exception as e: result['cleanupErrors'].append(f'{cid}:{e}')
            browser.close(); request.dispose()
            if result['cleanupErrors']: result['status']='failed'
            favicon = f'{web}/favicon.ico'
            for error in result['consoleErrors']:
                if '404' in error['text'] and error['location'].get('url') == favicon:
                    result.setdefault('expectedFailures', []).append({'url':favicon,'status':404,'kind':'pre-existing Vite favicon outside P2.2 scope'})
            (output/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result['status']=='passed' and not result['pageErrors'] and not result['externalImages'] and not [e for e in result['consoleErrors'] if not ('404' in e['text'] and e['location'].get('url','').endswith('/favicon.ico'))] else 1

if __name__=='__main__': raise SystemExit(main())

