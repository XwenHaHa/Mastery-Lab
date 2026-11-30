"""Isolated browser test for the authored Python-functions PPTX sample."""
from __future__ import annotations
import json, os, re
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

ROOT=Path(__file__).resolve().parents[2]
DECK=ROOT/'docs/qa/fixtures/pptx/05-python-functions-lesson.pptx'

def main():
    web=os.environ['P21_WEB_URL'].rstrip('/')
    api=os.environ['P21_API_URL'].rstrip('/')+'/api/v1'
    out=Path(os.environ['P21_OUTPUT_DIR']); result={'status':'running','checks':[],'pageErrors':[],'screenshots':[],'cleanupErrors':[]}; created=[]
    with sync_playwright() as p:
        req=p.request.new_context(timeout=30000)
        browser=p.chromium.launch(headless=True,executable_path=str(Path(os.environ['LOCALAPPDATA'])/'ms-playwright/chromium-1234/chrome-win64/chrome.exe'))
        page=browser.new_page(viewport={'width':1440,'height':1000})
        page.on('pageerror',lambda exc:result['pageErrors'].append(str(exc)))
        try:
            page.goto(web+'/courses/import',wait_until='networkidle')
            with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/courses/upload')) as event:
                page.locator('input[type=file]').set_input_files(str(DECK))
            response=event.value; assert response.status==201,response.text()
            course=response.json()['data'];created.append(course['id'])
            assert course['sourceType']=='pptx' and course['title']=='Python 函数' and course['knowledgePointCount']==7,course
            source=page.get_by_test_id('source-document-preview')
            expect(source.locator('.slide-nav button')).to_have_count(7)
            result['checks'].append('7 页/7 个知识点解析，课程标题为 Python 函数')
            source.locator('.slide-nav button').nth(3).click()
            expect(source).to_contain_text('完整示例：计算含税价格')
            expect(source).to_contain_text('def add_tax(price, rate):')
            expect(source).to_contain_text('return total')
            result['checks'].append('完整函数示例、调用与 return 内容可预览')
            source.locator('.slide-nav button').nth(4).click()
            expect(source.locator('.slide-table-wrap table tbody tr')).to_have_count(4)
            expect(source).to_contain_text('参数是输入')
            result['checks'].append('输入/返回值表格保留行列并正确预览')
            source.locator('.slide-nav button').nth(5).click()
            img=source.locator('.slide-images img').first
            expect(img).to_be_visible()
            decoded=img.evaluate("async el=>{try{await el.decode();return {width:el.naturalWidth,height:el.naturalHeight}}catch(e){return {error:String(e)}}}")
            assert decoded.get('width',0)>0 and decoded.get('height',0)>0,decoded
            expect(source.locator('.slide-notes')).to_contain_text('只提一个问题')
            result['image']=decoded;result['checks'].append('原创折扣流程图素材成功加载并由浏览器解码；讲者备注保留单问题引导')
            page.screenshot(path=str(out/'sample-slide-six.png'),full_page=True);result['screenshots'].append('sample-slide-six.png')
            page.get_by_role('button',name='确认创建课程',exact=True).click()
            page.wait_for_url(re.compile(rf'/courses/{course["id"]}(?:\?.*)?$'))
            saved=req.get(f'{api}/courses/{course["id"]}').json()['data'];assert saved['status']=='active'
            result['checks'].append('点击确认后课程状态持久化为 active')
            result['status']='passed'
        except Exception as exc:
            result.update({'status':'failed','error':repr(exc)})
            try:page.screenshot(path=str(out/'failure.png'),full_page=True)
            except Exception:pass
            raise
        finally:
            for cid in created:
                try:
                    resp=req.delete(f'{api}/courses/{cid}')
                    if not resp.ok:result['cleanupErrors'].append(f'{cid}:{resp.status}')
                except Exception as exc:result['cleanupErrors'].append(f'{cid}:{exc}')
            browser.close();req.dispose()
            if result['cleanupErrors']:result['status']='failed'
            (out/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result['status']=='passed' and not result['pageErrors'] else 1

if __name__=='__main__':raise SystemExit(main())
