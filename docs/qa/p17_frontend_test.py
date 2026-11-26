"""P1.7 frontend: real Vue/Element Plus components; deterministic HTTP fixtures, NOT real AI.
Run: python docs/qa/p17_frontend_test.py (starts isolated Vite, closes it on exit).
Browser: PLAYWRIGHT_CHROMIUM_EXECUTABLE, then Playwright default, then existing local fallback. Never downloads browsers.
PLAYWRIGHT_FFMPEG_EXECUTABLE optionally uses an installed VP8-capable FFmpeg to create the video fixture.
No existing backend/database/provider is changed. Real-material tests start an isolated local API/database. Results and screenshots are under apps/web/tests/artifacts.
"""
import json
import sys
sys.stdout.reconfigure(encoding="utf-8")
import os
from pathlib import Path
import socket
import subprocess
import time
import urllib.request
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / 'apps/web/tests/artifacts'
ARTIFACTS.mkdir(exist_ok=True)
CHROME = Path(os.environ.get('LOCALAPPDATA', '')) / 'ms-playwright/chromium-1234/chrome-win64/chrome.exe'
PNG = __import__('base64').b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=')
report = {'mode': 'real Vue components + fixture HTTP/SSE; unmocked isolated local API material lifecycle; no real AI', 'passed': [], 'failed': [], 'pageErrors': [], 'serializedAnswers': [], 'evaluatorChecks': []}


def resolve_chromium_executable(playwright):
    """Use an installed browser only; an explicit invalid override is an error."""
    override = os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE', '').strip()
    candidates = ([Path(override).expanduser()] if override else
                  [Path(playwright.chromium.executable_path), CHROME])
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate.resolve())
    checked = '\n'.join(f'  - {candidate}' for candidate in candidates)
    raise FileNotFoundError(
        'Chromium executable not found. Checked:\n' + checked +
        '\nSet PLAYWRIGHT_CHROMIUM_EXECUTABLE to an existing Chromium executable. '
        'This test does not download browsers.'
    )


def activity(kind, input_kind, payload=None, **extra):
    return {'id': 1, 'activityType': kind, 'status': 'ACTIVE', 'stage': 'INTERACT', 'attemptNo': 1,
            'hintCount': 0, 'studentInput': '', 'aiFeedback': '', 'result': None, 'materials': [],
            'definition': {'schemaVersion': 1, 'type': kind, 'stage': 'INTERACT', 'knowledgePointId': 11,
                           'title': 'Test ' + kind, 'objective': 'One learning point',
                           'content': [{'kind': 'markdown', 'text': 'Explanation before interaction'}],
                           'interaction': {'inputKind': input_kind, 'prompt': 'One question', 'payload': payload or {}},
                           'evaluation': {'mode': ({'TEXT_EXPLANATION':'NONE','CODE_DEMO':'EXACT','MULTIPLE_CHOICE':'EXACT','FILL_IN_BLANK':'NORMALIZED','STEP_ORDERING':'EXACT','CALCULATION':'NUMERIC','AUDIO_EXERCISE':('EXACT' if input_kind=='CHOICE' else 'NORMALIZED')}.get(kind,'RUBRIC_AI'))}}, **extra}


def run_test(name, fn):
    try:
        fn()
        report['passed'].append(name)
        print('PASS', name, flush=True)
    except Exception as exc:
        report['failed'].append({'name': name, 'error': str(exc)})
        print('FAIL', name, str(exc)[:400], flush=True)


def renderer_tests(page, base):
    def mount(a, draft=''):
        page.goto(base + '/tests/p17.html')
        page.wait_for_function('window.p17 !== undefined')
        page.evaluate('([a,d]) => { window.p17.activity=a; window.p17.draft=d }', [a, draft])
        expect(page.locator('.activity-renderer')).to_be_visible()

    def unsupported():
        mount(activity('PRACTICAL_TASK', 'DELIVERABLE', {'requiresUpload': True}))
        expect(page.get_by_text('暂不支持', exact=False).first).to_be_visible()
        expect(page.locator('textarea')).to_have_count(0)
        expect(page.get_by_role('button', name='提交回答')).to_be_disabled()
    run_test('practical file deliverables explicitly unsupported', unsupported)

    def blank_restore():
        mount(activity('FILL_IN_BLANK', 'BLANKS', {'blanks': [{'id': 'x', 'label': 'f(x) [1]'}]}), 'f(x) [1]：42')
        expect(page.locator('input')).to_have_value('42')
    run_test('blank labels with regex characters restore literally', blank_restore)

    def media_security():
        a=activity('IMAGE_ANALYSIS', 'SHORT_TEXT')
        a['definition']['content'] = [
            {'kind': 'markdown', 'text': '![leak](https://evil.invalid/track)\n\n![missing](material://900)'},
            {'kind': 'image', 'materialId': 901, 'alt': 'missing'},
            {'kind': 'diagram', 'format': 'svg', 'payload': '<svg onload="alert(1)"></svg>'}]
        mount(a)
        expect(page.locator('img')).to_have_count(0)
        expect(page.locator('.activity-content svg')).to_have_count(0)
    run_test('no arbitrary URL or unverified material fallback / raw SVG', media_security)

    def feedback_restore():
        mount(activity('SHORT_ANSWER', 'SHORT_TEXT', studentInput='persisted answer', status='COMPLETED',
                       result={'verdict': 'CORRECT', 'score': 1, 'feedback': 'Saved feedback'}))
        expect(page.locator('textarea')).to_have_value('persisted answer')
        expect(page.get_by_text('Saved feedback', exact=False)).to_be_visible()
        expect(page.get_by_role('button', name='提交回答')).to_be_disabled()
    run_test('persisted answer and result restore read-only', feedback_restore)

    def evaluation_origin():
        for origin,label in [('server','服务端确定性评价'),('model','模型反馈')]:
            mount(activity('SHORT_ANSWER','SHORT_TEXT',status='COMPLETED',result={'verdict':'CORRECT','feedback':'Saved evaluation','evaluatedBy':origin}))
            expect(page.locator('.activity-result')).to_contain_text(label)
    run_test('result distinguishes actual server evaluation from model feedback',evaluation_origin)

    def video_short():
        mount(activity('VIDEO_ANALYSIS', 'SHORT_TEXT'))
        expect(page.locator('input')).to_have_count(0)
        page.locator('textarea').fill('observed relationship')
        page.get_by_role('button', name='提交回答').click()
        assert page.evaluate('window.p17.submissions') == ['observed relationship']
    run_test('video SHORT_TEXT is not forced into timestamp serialization', video_short)

    cases = [
        ('IMAGE_ANALYSIS','SHORT_TEXT',{},['gear relationship'], 'gear relationship'),
        ('FORMULA_DERIVATION','STEPS',{'steps':[{'id':'one','title':'Step 1','body':'SECRET_EXPECTED'}]},['x = 2'], '1. x = 2'),
        ('FORMULA_DERIVATION','STEPS',{},['subtract 2'], '1. subtract 2'),
        ('DIAGRAM_WALKTHROUGH','HOTSPOT_ORDER',{'hotspots':[{'id':'a','label':'Gear A'},{'id':'b','label':'Gear B'}]},[], '[b]、[a]'),
        ('CODE_DEMO','PREDICT_OUTPUT',{'expectedOutput':'SECRET_EXPECTED'},['first\nsecond'], 'first\nsecond'),
        ('MULTIPLE_CHOICE','CHOICE',{'options':[{'id':'a','label':'A'},{'id':'b','label':'B'}],'correctOptionIds':['SECRET_EXPECTED']},[], '[b]'),
        ('MULTIPLE_CHOICE','CHOICE',{'options':[{'id':'a','label':'A'},{'id':'b','label':'B'}],'multiple':True},[], '[a]、[b]'),
        ('FILL_IN_BLANK','BLANKS',{'blanks':[{'id':'x','label':'f(x) [1]','acceptedAnswers':['SECRET_EXPECTED']},{'id':'y','label':'B'}]},['two','three'], 'f(x) [1]：two；B：three'),
        ('SHORT_ANSWER','SHORT_TEXT',{'answer':'SECRET_EXPECTED'},['my answer'], 'my answer'),
        ('STEP_ORDERING','ORDER',{'items':[{'id':'a','label':'First'},{'id':'b','label':'Second'}],'correctOrder':['SECRET_EXPECTED']},[], '[b]、[a]'),
        ('CALCULATION','CALCULATION',{'unit':'kg','value':'SECRET_EXPECTED'},['-2.5'], '答案：-2.5'),
        ('CALCULATION','CALCULATION',{'unit':'kg'},['-2.5e-3'], '答案：-2.5e-3'),
        ('CONVERSATION','DIALOGUE',{'turns':[{'role':'teacher','text':'How are you?'}]},['I am well'], 'I am well'),
        ('AUDIO_EXERCISE','DICTATION',{'acceptedAnswers':['SECRET_EXPECTED']},['dictation'], 'dictation'),
        ('AUDIO_EXERCISE','CHOICE',{'options':[{'id':'a','label':'A'},{'id':'b','label':'B'}]},[], '[b]'),
        ('VIDEO_ANALYSIS','TIMESTAMP_ANSWER',{},['01:23','rotation'], '时间点：01:23；分析：rotation'),
        ('VIDEO_ANALYSIS','SHORT_TEXT',{},['motion'], 'motion'),
    ]
    for kind, input_kind, payload, values, expected in cases:
        def check_case(kind=kind,input_kind=input_kind,payload=payload,values=values,expected=expected):
            a=activity(kind,input_kind,payload)
            mount(a)
            assert 'SECRET_EXPECTED' not in page.locator('.activity-renderer').inner_text()
            assert 'SECRET_EXPECTED' not in page.locator('.activity-renderer').inner_html()
            if input_kind=='CHOICE':
                choices=page.locator('.el-checkbox' if payload.get('multiple') else '.el-radio')
                if payload.get('multiple'): choices.nth(0).click()
                choices.nth(1).click()
            elif input_kind in ['ORDER','HOTSPOT_ORDER']:
                page.get_by_role('button',name='下移',exact=True).first.click()
            else:
                fields=page.locator('input:not([type=radio]):not([type=checkbox]), textarea')
                for index,value in enumerate(values): fields.nth(index).fill(value)
            submit=page.locator('.activity-actions button')
            expect(submit).to_be_enabled()
            submit.click()
            assert page.evaluate('window.p17.submissions')==[expected],page.evaluate('window.p17.submissions')
            report['serializedAnswers'].append({'kind':kind,'inputKind':input_kind,'payload':payload,'content':page.evaluate('window.p17.submissions[0]')})
            a.update(studentInput=expected,status='COMPLETED',result={'feedback':'Persisted evaluation','verdict':'CORRECT'})
            # A new document + fresh component instance from server state, not localStorage.
            mount(a)
            expect(page.get_by_text('Persisted evaluation',exact=True)).to_be_visible()
            expect(page.locator('.activity-actions button')).to_be_disabled()
            if input_kind=='CHOICE':
                checked=page.locator('input:checked').evaluate_all('(els)=>els.map(el=>el.value)')
                assert checked==(['a','b'] if payload.get('multiple') else ['b']),checked
            elif input_kind in ['ORDER','HOTSPOT_ORDER']:
                assert page.locator('.order-label').first.inner_text() in ['Second','Gear B']
            else:
                fields=page.locator('input:not([type=radio]):not([type=checkbox]), textarea')
                for index,value in enumerate(values): expect(fields.nth(index)).to_have_value(value)
        run_test(kind+'/'+input_kind+('/multi' if payload.get('multiple') else '/scientific' if kind=='CALCULATION' and 'e-' in expected else '/free-steps' if kind=='FORMULA_DERIVATION' and not payload else '')+' render-submit-feedback-refresh',check_case)

    def legacy_reading():
        for kind in ['TEXT_EXPLANATION','CODE_DEMO','DIAGRAM_WALKTHROUGH']:
            a=activity(kind,'NONE')
            a['definition']['evaluation']['mode']='NONE'
            mount(a)
            expect(page.locator('.activity-confirm')).to_contain_text('仅供阅读')
            expect(page.locator('input,textarea')).to_have_count(0)
            expect(page.locator('.activity-actions button:enabled')).to_have_count(0)
            assert page.evaluate('window.p17.draft')==''
            assert page.evaluate('window.p17.submissions')==[]
        mount(activity('SHORT_ANSWER','SHORT_TEXT',studentInput='saved but still active'))
        page.evaluate('window.p17.disabled=true')
        expect(page.locator('textarea')).to_be_disabled()
        expect(page.locator('.activity-actions button:enabled')).to_have_count(0)
    run_test('NONE legacy content is reading-only, and disabled history never submits',legacy_reading)

    for kind,input_kind,mode in [('TEXT_EXPLANATION','REFLECTION','RUBRIC_AI'),('SHORT_ANSWER','SHORT_TEXT','NONE'),('AUDIO_EXERCISE','AUDIO_RESPONSE','RUBRIC_AI'),('PRACTICAL_TASK','DELIVERABLE','MANUAL'),('NEW_FUTURE_TYPE','SHORT_TEXT','RUBRIC_AI'),('SHORT_ANSWER','FILE_UPLOAD','RUBRIC_AI')]:
        def check_blocked(kind=kind,input_kind=input_kind,mode=mode):
            a=activity(kind,input_kind);a['definition']['evaluation']['mode']=mode
            mount(a)
            expect(page.locator('textarea')).to_have_count(0)
            expect(page.locator('.activity-actions button')).to_be_disabled()
            page.get_by_role('button',name='请老师换一个活动').click()
            assert page.evaluate('window.p17.regenerations')==1
        run_test(kind+'/'+input_kind+' explicitly blocked; regenerate works',check_blocked)

    def validation():
        mount(activity('FILL_IN_BLANK','BLANKS',{'blanks':[{'id':'a','label':'A'},{'id':'b','label':'B'}]}))
        page.locator('input').nth(0).fill('one')
        expect(page.locator('.activity-actions button')).to_be_disabled()
        page.locator('input').nth(1).fill('two;three')
        expect(page.locator('.activity-actions button')).to_be_disabled()
        mount(activity('CALCULATION','CALCULATION'))
        page.locator('input').fill('2+3=5')
        expect(page.locator('.activity-actions button')).to_be_disabled()
        mount(activity('VIDEO_ANALYSIS','TIMESTAMP_ANSWER'))
        page.locator('input').fill('01:99')
        page.locator('textarea').fill('analysis')
        expect(page.locator('.activity-actions button')).to_be_disabled()
        mount(activity('SHORT_ANSWER','SHORT_TEXT'))
        page.evaluate("window.p17.draft='x'.repeat(8001)")
        expect(page.locator('.activity-actions button')).to_be_disabled()
    run_test('incomplete / ambiguous / overlength input cannot submit',validation)

    def verified_media():
        a=activity('IMAGE_ANALYSIS','SHORT_TEXT')
        a['materials']=[{'materialId':41,'exists':True,'courseId':7,'kind':'image','mimeType':'image/png','fileName':'safe.png','caption':'gear','url':'/api/v1/courses/7/materials/41/content'}]
        a['definition']['content']=[{'kind':'markdown','text':'![gear](material://41)'},{'kind':'image','materialId':41,'alt':'gear'}]
        page.route('**/courses/7/materials/41/content',lambda route:route.fulfill(content_type='image/png',body=PNG))
        mount(a)
        expect(page.locator('.activity-content img')).to_have_attribute('src','/api/v1/courses/7/materials/41/content')
        a['materials'][0]['courseId']=8
        mount(a)
        expect(page.locator('img')).to_have_count(0)
        page.unroute('**/courses/7/materials/41/content')
    run_test('verified material:// renders scoped URL; foreign course stays unavailable',verified_media)

    def deleted_markdown_image():
        a=activity('IMAGE_ANALYSIS','SHORT_TEXT')
        a['materials']=[{'materialId':41,'exists':True,'courseId':7,'kind':'image','mimeType':'image/png','url':'/api/v1/courses/7/materials/41/content'}]
        a['definition']['content']=[{'kind':'markdown','text':'![removed](material://41)'}]
        page.route('**/courses/7/materials/41/content',lambda route:route.fulfill(status=404,body='Not found'))
        mount(a)
        expect(page.locator('.activity-content')).to_contain_text('素材不可用')
        expect(page.locator('.activity-content img')).to_have_count(0)
        page.unroute('**/courses/7/materials/41/content')
    run_test('deleted Markdown material renders explicit unavailable state after HTTP error',deleted_markdown_image)

    def rich_content():
        page.route('**/courses/7/materials/41/content',lambda route:route.fulfill(content_type='image/png',body=PNG))
        a=activity('DIAGRAM_WALKTHROUGH','NONE')
        a['definition']['evaluation']['mode']='NONE'
        a['materials']=[{'materialId':41,'exists':True,'courseId':7,'kind':'image','mimeType':'image/png','fileName':'safe.png','caption':'gear','url':'/api/v1/courses/7/materials/41/content'}]
        a['definition']['content']=[{'kind':'code','language':'python','code':'print("hello")'},
          {'kind':'latex','expression':'x^2','display':True},{'kind':'table','headers':['Part','Ratio'],'rows':[['A','2']]},
          {'kind':'diagram','format':'image','payload':'material://41','caption':'gear diagram'},
          {'kind':'diagram','format':'svg','payload':'<svg onload="window.bad=1"></svg>','caption':'raw SVG blocked'},
          {'kind':'markdown','text':'[unsafe](https://evil.invalid/track)'}]
        mount(a)
        expect(page.locator('.activity-content .md-code')).to_contain_text('print')
        expect(page.locator('.activity-content .katex-display')).to_be_visible()
        expect(page.locator('.activity-content table')).to_contain_text('Ratio')
        expect(page.locator('.activity-content img')).to_have_attribute('src','/api/v1/courses/7/materials/41/content')
        expect(page.locator('.activity-content a')).to_have_count(0)
        expect(page.locator('.activity-content svg[onload]')).to_have_count(0)
        page.screenshot(path=str(ARTIFACTS/'rich-activity.png'),full_page=True)
    run_test('rich content code/math/table/verified image diagram without unsafe links/SVG',rich_content)
    page.unroute('**/courses/7/materials/41/content')




def app_tests(page, base):
    import copy
    # Obtain the actual v1/v2 metadata from the isolated local backend, not an empty surrogate.
    response=page.request.get(base+'/api/v1/meta/teaching')
    assert response.ok,response.text()
    meta=response.json()['data']
    v2_labels=[stage['label'] for stage in meta['pipelines']['2']]
    v1_labels=[stage['label'] for stage in meta['pipelines']['1']]
    assert meta['defaultPipelineVersion']==2 and len(v2_labels)==8 and len(v1_labels)==6
    report['teachingMeta']=meta

    def assert_stages(labels, current):
        expect(page.locator('.teaching-stages li')).to_have_text(labels)
        expect(page.locator('.teaching-stages li[aria-current=step]')).to_have_text(current)
    counts={'total':1,'notStarted':0,'inProgress':1,'review':0,'completed':0}
    point={'id':11,'chapterId':2,'courseId':7,'chapterTitle':'Chapter','courseTitle':'QA course','title':'Point',
           'description':'Point description','content':'Source text','sortOrder':0,'codeCount':0,'contentLength':11,
           'learningStatus':'in_progress','masteryState':'UNDERSTANDING','masteryLabel':'Learning','masteryLevel':1,
           'lastStudiedAt':None,'previousId':None,'nextId':None}
    course={'id':7,'title':'QA course','description':'Course description','status':'active','icon':'','sourceType':'markdown',
            'sourceName':'qa.md','sourceBytes':11,'chapterCount':1,'knowledgePointCount':1,'codeCount':0,'progress':10,
            'statusCounts':counts,'lastStudiedAt':None,'createdAt':'2026-11-23T08:00:00Z','updatedAt':'2026-11-23T08:00:00Z',
            'warnings':[],'stats':{},'chapters':[{'id':2,'courseId':7,'title':'Chapter','description':'','sortOrder':0,
            'codeCount':0,'knowledgePoints':[point],'statusCounts':counts,'progress':10}]}
    current=activity('MULTIPLE_CHOICE','CHOICE',{'options':[{'id':'a','label':'Choice A'},{'id':'b','label':'Choice B'}]})
    teaching={'sessionId':31,'revision':2,'pipelineVersion':2,'currentStage':'INTERACT','stageStatus':'WAITING_USER',
              'paused':False,'goal':'Goal','nextStep':'Next','allowedActions':['ANSWER','ASK','REGENERATE','PAUSE'],
              'completedStages':['UNDERSTAND'],'currentQuestion':'One question','currentActivity':current,'lastActivity':None,
              'pairStep':0,'pairTotalSteps':0,'checkAttempts':0,'pairAttempts':0,'verifyAttempts':0,'stageCounters':{},
              'hintCount':0,'verifyHintCount':0,'backtrackCount':0,'masteryState':'UNDERSTANDING','verificationResult':None,
              'legacyCompletion':False,'summary':'','errorMessage':'','completedAt':None,'lastActivityAt':'2026-11-23T08:00:00Z'}
    bp={'sessionId':31,'courseId':7,'knowledgePointId':11,'activityId':71,'currentStage':'INTERACT','stageStatus':'WAITING_USER',
        'revision':2,'paused':False,'inputMode':'ANSWER','draftAnswer':'[a]','currentQuestion':'One question','completedStages':[],
        'clientSeq':1,'accepted':True,'updatedAt':'2026-11-23T08:00:00Z'}
    session={'id':31,'course':course,'point':point,'messages':[],'model':{'id':1,'name':'QA fixture','modelName':'fixture'},'streaming':False}
    assets=[{'id':41,'courseId':7,'fileName':'diagram.png','kind':'image','mimeType':'image/png','sizeBytes':68,
             'caption':'Gear description','url':'/api/v1/courses/7/materials/41/content','createdAt':'2026-11-23T08:00:00Z'},
            {'id':42,'courseId':7,'fileName':'bad.png','kind':'image','mimeType':'image/png','sizeBytes':68,
             'caption':'untrusted','url':'https://evil.invalid/tracker','createdAt':'2026-11-23T08:00:00Z'}]
    calls=[]
    def api(route):
        from urllib.parse import urlparse
        path=urlparse(route.request.url).path.removeprefix('/api/v1')
        method=route.request.method
        body=route.request.post_data or ''
        calls.append((method,path,body))
        data=None
        if path.endswith('/content'):
            import base64
            route.fulfill(status=200,content_type='image/png',body=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII='));return
        if path=='/courses/7': data=course
        elif path=='/courses/7/progress': data={'recent':[],'progress':10,'statusCounts':counts,'chapters':[]}
        elif path=='/knowledge-points/11': data=point
        elif path=='/courses/7/knowledge-points/11':
            point.update(json.loads(body));data=point
        elif path=='/models': data=[]
        elif path=='/meta/teaching': data=meta
        elif path in ['/classroom/sessions','/classroom/sessions/31']: data=session
        elif path=='/classroom/sessions/31/teaching': data=teaching
        elif path=='/classroom/sessions/31/teaching/actions':
            request=json.loads(body)
            result=copy.deepcopy(teaching['currentActivity'])
            result.update(studentInput=request['content'],status='COMPLETED',aiFeedback='Teacher feedback',result={'verdict':'CORRECT','score':1,'feedback':'Saved result','evaluatedBy':'server'})
            teaching.update(currentActivity=None,lastActivity=result,currentQuestion=None,currentStage='DEMONSTRATE',stageStatus='ACTIVE',revision=teaching['revision']+1,allowedActions=['ASK','CONTINUE'])
            msg={'id':92,'role':'assistant','content':'Teacher feedback','status':'completed','modelName':'fixture','errorMessage':'','createdAt':'2026-11-23T08:01:00Z'}
            session['messages']=[msg]
            route.fulfill(status=200,content_type='text/event-stream',body='event: done\ndata: '+json.dumps({'sessionId':31,'messageId':92,'status':'completed','message':msg,'teaching':teaching})+'\n\n');return
        elif path=='/learning/activities/start': data={'id':71,'activeSeconds':0,'status':'active'}
        elif path.startswith('/learning/activities/'): data={'id':71,'activeSeconds':0,'status':'active'}
        elif path=='/learning/sessions/31/breakpoint':
            if method=='PUT':
                bp.update(json.loads(body))
                bp.update(currentStage=teaching['currentStage'],stageStatus=teaching['stageStatus'],currentQuestion=teaching['currentQuestion'],revision=teaching['revision'])
            data=bp
        elif path=='/courses/7/materials':
            if method=='POST':
                asset={'id':43,'courseId':7,'fileName':'uploaded.wav','kind':'audio','mimeType':'audio/wav','sizeBytes':44,
                       'caption':'Uploaded description','url':'/api/v1/courses/7/materials/43/content','createdAt':'2026-11-23T08:02:00Z'}
                assets.insert(0,asset);data=asset
            else: data=assets
        elif path.startswith('/courses/7/materials/'):
            id=int(path.rsplit('/',1)[1])
            if method=='DELETE': assets[:]=[a for a in assets if a['id']!=id]
            else: data=next((a for a in assets if a['id']==id),None)
        else:
            route.fulfill(status=404,content_type='application/json',body=json.dumps({'code':404,'message':'Unexpected fixture route '+path}));return
        route.fulfill(status=200,content_type='application/json',body=json.dumps({'code':0,'message':'ok','data':data}))
    page.route('**/api/v1/**',api)

    def classroom_loop():
        page.goto(base+'/tests/p17.html?view=classroom')
        expect(page.locator('.activity-renderer')).to_be_visible()
        assert_stages(v2_labels,'互动检查')
        expect(page.get_by_role('radio',name='Choice A')).to_be_checked()
        page.locator('.el-radio').filter(has_text='Choice B').click()
        page.locator('.activity-renderer').get_by_role('button',name='提交回答',exact=True).click()
        expect(page.get_by_text('Saved result',exact=False)).to_be_visible()
        action=json.loads(next(body for method,path,body in calls if path.endswith('/teaching/actions')))
        assert action['action']=='ANSWER' and action['content']=='[b]'
        assert action.get('activityId')==1, action
        assert action['expectedRevision']==2
        page.reload()
        expect(page.get_by_text('Saved result',exact=False)).to_be_visible()
        expect(page.locator('.activity-renderer').get_by_role('radio',name='Choice B')).to_be_checked()
        expect(page.locator('.activity-renderer').get_by_role('button',name='提交回答',exact=True)).to_be_disabled()
        assert_stages(v2_labels,'示范演示')
        expect(page.locator('.resume-note')).to_contain_text('示范演示')
        expect(page.locator('.resume-note')).not_to_contain_text('DEMONSTRATE')
        page.screenshot(path=str(ARTIFACTS/'classroom-result.png'),full_page=True)
        page.locator('.last-activity .activity-actions button').scroll_into_view_if_needed()
        expect(page.locator('.last-activity .activity-actions button')).to_be_disabled()
        assert_stages(v2_labels,'示范演示')
        page.screenshot(path=str(ARTIFACTS/'classroom-readonly-answer.png'),full_page=True)
    run_test('Classroom ANSWER activityId + result survives stage transition and refresh',classroom_loop)

    def metadata_fallback(version):
        snapshot=copy.deepcopy(teaching)
        bp_snapshot=copy.deepcopy(bp)
        def offline(route):
            route.fulfill(status=503,content_type='application/json',body=json.dumps({'code':503,'message':'Metadata unavailable'}))
        page.route('**/meta/teaching',offline)
        try:
            teaching.update(pipelineVersion=version,currentStage='DEMONSTRATE' if version==2 else 'NEXT')
            bp.update(currentStage=teaching['currentStage'])
            page.reload()
            assert_stages(v2_labels if version==2 else v1_labels,'示范演示' if version==2 else '本节总结')
            expect(page.locator('.resume-note')).to_contain_text('示范演示' if version==2 else '本节总结')
        finally:
            teaching.clear();teaching.update(snapshot)
            bp.clear();bp.update(bp_snapshot)
            page.unroute('**/meta/teaching',offline)
    run_test('v2 metadata failure retains eight stages and Chinese recovery label',lambda:metadata_fallback(2))
    run_test('v1 metadata failure retains six legacy stages and labels',lambda:metadata_fallback(1))

    def legacy_meta():
        snapshot=copy.deepcopy(teaching)
        bp_snapshot=copy.deepcopy(bp)
        try:
            teaching.pop('pipelineVersion',None)
            teaching.update(currentStage='NEXT')
            bp.update(currentStage='NEXT')
            page.reload()
            assert_stages(v1_labels,'本节总结')
            expect(page.locator('.resume-note')).to_contain_text('本节总结')
        finally:
            teaching.clear();teaching.update(snapshot)
            bp.clear();bp.update(bp_snapshot)
    run_test('missing-version legacy session never upgrades to default v2 metadata',legacy_meta)

    def stale_breakpoint():
        teaching.update(currentActivity=activity('SHORT_ANSWER','SHORT_TEXT'),lastActivity=None,currentQuestion='New question',
                        currentStage='INTERACT',stageStatus='WAITING_USER',revision=4,allowedActions=['ASK','ANSWER','REGENERATE'])
        bp.update(draftAnswer='OLD ANSWER',inputMode='ANSWER',currentStage='INTERACT',currentQuestion='Old question')
        page.goto(base+'/tests/p17.html?view=classroom')
        expect(page.locator('.activity-renderer textarea')).to_have_value('')
        with page.expect_response(lambda res: res.request.method=='PUT' and 'breakpoint' in res.url and 'new answer draft' in (res.request.post_data or '')):
            page.locator('.activity-renderer textarea').fill('new answer draft')
        page.reload()
        expect(page.locator('.activity-renderer textarea')).to_have_value('new answer draft')
    run_test('stale question draft discarded; current answer draft saved and restored',stale_breakpoint)

    def rejected_answer():
        def reject(route):
            route.fulfill(status=409,content_type='application/json',body=json.dumps({'code':409,'message':'Stale activity'}))
        page.route('**/classroom/sessions/31/teaching/actions',reject)
        page.locator('.activity-renderer textarea').fill('keep for retry')
        page.locator('.activity-renderer .activity-actions button').click()
        expect(page.get_by_text('Stale activity',exact=True).first).to_be_visible()
        expect(page.locator('.activity-renderer textarea')).to_have_value('keep for retry')
        page.unroute('**/classroom/sessions/31/teaching/actions',reject)
    run_test('rejected ANSWER keeps current draft instead of discarding it',rejected_answer)

    def exact_whitespace():
        a=activity('CODE_DEMO','PREDICT_OUTPUT',id=9)
        a['definition']['evaluation']['mode']='EXACT'
        teaching.update(currentActivity=a,lastActivity=None,currentQuestion='Predict output',currentStage='INTERACT',
                        stageStatus='WAITING_USER',revision=5,allowedActions=['ASK','ANSWER','REGENERATE'])
        bp.update(draftAnswer='',inputMode='ANSWER',currentQuestion='Predict output')
        page.goto(base+'/tests/p17.html?view=classroom')
        content='  first\nsecond  \n'
        page.locator('.activity-renderer textarea').fill(content)
        page.locator('.activity-renderer .activity-actions button').click()
        expect(page.get_by_text('Saved result',exact=False)).to_be_visible()
        action=json.loads([body for method,path,body in calls if path.endswith('/teaching/actions')][-1])
        assert action['content']==content,repr(action['content'])
        assert action['activityId']==9 and action['expectedRevision']==5
        page.reload()
        expect(page.locator('.last-activity textarea')).to_have_value(content)
    run_test('EXACT prediction keeps leading/trailing whitespace through classroom and refresh',exact_whitespace)

    def material_flow():
        page.goto(base+'/tests/p17.html?view=course')
        expect(page.get_by_text('diagram.png',exact=True)).to_be_visible()
        assert page.locator('img[src^="https://evil.invalid"]').count()==0
        expect(page.get_by_text('Gear description',exact=True)).to_be_visible()
        card=page.locator('.material-card').filter(has_text='diagram.png')
        card.locator('.material-preview').click()
        expect(page.get_by_role('dialog')).to_be_visible()
        assert any(path=='/courses/7/materials/41' for _,path,_ in calls)
        page.get_by_role('dialog').get_by_label('Close this dialog').click()
        card.get_by_role('button',name='复制引用').click()
        assert page.evaluate('navigator.clipboard.readText()')=='material://41'
        page.locator('.caption-input input').fill('Uploaded description')
        page.locator('input[type=file]').set_input_files({'name':'uploaded.wav','mimeType':'audio/wav','buffer':b'RIFF'+b'0'*40})
        expect(page.get_by_text('uploaded.wav',exact=True)).to_be_visible()
        uploaded=page.locator('.material-card').filter(has_text='uploaded.wav')
        uploaded.get_by_role('button',name='插入正文').click()
        expect(page.get_by_text('已插入当前知识点正文',exact=True)).to_be_visible()
        assert 'material://43' in point['content']
        uploaded.get_by_role('button',name='删除',exact=True).click()
        page.get_by_role('dialog').get_by_role('button',name='删除',exact=True).click()
        expect(page.get_by_text('uploaded.wav',exact=True)).to_have_count(0)
        assert any(method=='DELETE' and path=='/courses/7/materials/43' for method,path,_ in calls)
        expect(page.get_by_role('dialog')).to_have_count(0)
        expect(page.locator('.el-message')).to_have_count(0)
        page.screenshot(path=str(ARTIFACTS/'materials.png'),full_page=True)
    run_test('course material safe preview/upload/scoped delete/copy/use for audio',material_flow)
    page.unroute('**/api/v1/**',api)


def evaluator_checks():
    """Feed actual browser-emitted strings to the real current backend evaluator (no server/DB)."""
    script = r"""
import copy,json,sys
sys.path.insert(0,sys.argv[1])
from app.services.activity_protocol import TeachingActivityDefinition,evaluate_deterministic
checks=[]
for case in json.load(sys.stdin):
    kind=case['kind']; input_kind=case['inputKind']; payload=copy.deepcopy(case['payload']); content=case['content']
    mode=None
    if input_kind=='NONE' or kind=='TEXT_EXPLANATION': mode='NONE'
    elif input_kind=='CHOICE':
        mode='EXACT';payload['correctOptionIds']=['a','b'] if payload.get('multiple') else ['b']
    elif kind=='FILL_IN_BLANK':
        mode='NORMALIZED'
        for blank,value in zip(payload['blanks'],['two','three']): blank['acceptedAnswers']=[value]
    elif input_kind in ('ORDER','HOTSPOT_ORDER'): mode='EXACT';payload['correctOrder']=['b','a']
    elif kind=='CALCULATION': mode='NUMERIC';payload['value']='-0.0025' if 'e-' in content else '-2.5'
    elif input_kind=='PREDICT_OUTPUT': mode='EXACT';payload['expectedOutput']='first\nsecond'
    elif input_kind=='DICTATION': mode='NORMALIZED';payload['acceptedAnswers']=['dictation']
    if not mode: continue
    definition=TeachingActivityDefinition.model_validate({'type':kind,'stage':'INTERACT','knowledgePointId':11,
        'title':'Evaluator contract test','objective':'Evaluate the string emitted by the real component',
        'interaction':{'inputKind':input_kind,'prompt':'One question','payload':payload},'evaluation':{'mode':mode}})
    result=evaluate_deterministic(definition,content)
    assert result.verdict=='CORRECT',(kind,input_kind,content,result.model_dump())
    checks.append({'kind':kind,'inputKind':input_kind,'mode':mode,'verdict':result.verdict})
print(json.dumps(checks))
"""
    env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PYTHONIOENCODING':'utf-8'}
    result=subprocess.run([str(ROOT/'apps/api/.venv/Scripts/python.exe'),'-c',script,str(ROOT/'apps/api')],
        input=json.dumps(report['serializedAnswers']),text=True,encoding='utf-8',capture_output=True,env=env)
    assert result.returncode==0,result.stderr
    report['evaluatorChecks']=json.loads(result.stdout)
    assert len(report['evaluatorChecks'])>=10


def real_material_tests(page, base):
    """Unmocked UI + local HTTP + SQLite/filesystem; no provider/model requests."""
    import io
    import wave

    def create_course(name):
        response=page.request.post(base+'/api/v1/courses/upload',multipart={'file':{
            'name':'qa.md','mimeType':'text/markdown','buffer':f'# {name}\n\n## Gears\n\n### Motion\n\nObserve two gears.'.encode()}})
        assert response.ok,response.text()
        course=response.json()['data']
        response=page.request.post(base+f"/api/v1/courses/{course['id']}/confirm")
        assert response.ok,response.text()
        return course

    course=create_course('P17 real local materials')
    foreign=create_course('P17 other course')
    cid=course['id']
    page.goto(base+f'/courses/{cid}')
    expect(page.locator('.caption-input input')).to_be_visible()
    expect(page.locator('.reader-body')).to_contain_text('Observe two gears.')
    expect(page.locator('.materials-empty')).to_contain_text('50 MiB')
    for size in [0,50*1024*1024+1]:
        page.locator('input[type=file]').evaluate('''(input,size)=>{
            const data=new DataTransfer();
            data.items.add(new File([new Uint8Array(size)],'too-large.png',{type:'image/png'}));
            input.files=data.files;input.dispatchEvent(new Event('change',{bubbles:true}));
        }''',size)
        expect(page.get_by_text('请选择非空且不超过 50 MiB 的素材文件',exact=True).last).to_be_visible()
        expect(page.locator('.material-card')).to_have_count(0)
    wav=io.BytesIO()
    with wave.open(wav,'wb') as out:
        out.setnchannels(1);out.setsampwidth(2);out.setframerate(8000);out.writeframes(b'\0\0'*4000)
    # Optional installed FFmpeg override avoids Playwright recorder/version coupling.
    # This still creates a real VP8/WebM which the browser must decode below.
    ffmpeg = os.environ.get('PLAYWRIGHT_FFMPEG_EXECUTABLE', '').strip()
    if ffmpeg:
        executable = Path(ffmpeg).expanduser().resolve()
        assert executable.is_file(), f'FFmpeg executable not found: {executable}'
        video_page = page.context.browser.new_page(viewport={'width':128,'height':128})
        try:
            video_page.set_content('<body style="background:blue;color:white">P17 local video fixture</body>')
            frame = video_page.screenshot(type='jpeg')
        finally:
            video_page.close()
        encoded = subprocess.run([str(executable), '-loglevel', 'error', '-f', 'image2pipe',
            '-framerate', '10', '-vcodec', 'mjpeg', '-i', 'pipe:0', '-c:v', 'libvpx',
            '-an', '-f', 'webm', 'pipe:1'], input=frame * 10, capture_output=True, timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        assert encoded.returncode == 0, encoded.stderr.decode('utf-8', errors='replace')
        video = encoded.stdout
    else:
        # Canvas MediaRecorder produced header-only WebM on Windows; record real frames.
        video_context=page.context.browser.new_context(record_video_dir=str(ARTIFACTS),record_video_size={'width':128,'height':128})
        video_page=video_context.new_page()
        video_page.set_content('<body style="background:blue;color:white">P17 local video fixture</body>')
        video_page.wait_for_timeout(1000)  # fixture duration, not a UI readiness wait
        recording=video_page.video
        video_context.close()
        video=Path(recording.path()).read_bytes()
    assert len(video)>200,'Invalid generated video fixture'
    assets=[]
    for name,mime,kind,buffer in [('real.png','image/png','image',PNG),('real.wav','audio/wav','audio',wav.getvalue()),('real.webm','video/webm','video',video)]:
        page.locator('.caption-input input').fill('Real '+kind+' description')
        with page.expect_response(lambda response: response.request.method=='POST' and response.url.endswith(f'/courses/{cid}/materials')) as uploaded:
            page.locator('input[type=file]').set_input_files({'name':name,'mimeType':mime,'buffer':buffer})
        assert uploaded.value.ok,uploaded.value.text()
        asset=uploaded.value.json()['data'];assets.append(asset)
        assert asset['url']==f"/api/v1/courses/{cid}/materials/{asset['id']}/content",asset
        card=page.locator('.material-card').filter(has_text=name)
        expect(card).to_contain_text(kind)
        expect(card).to_contain_text('Real '+kind+' description')
        expect(card.locator('.material-sub')).to_contain_text(str(__import__('datetime').date.today().year))
        card.locator('.material-preview').click()
        dialog=page.get_by_role('dialog')
        media=dialog.locator('img' if kind=='image' else kind)
        expect(media).to_have_attribute('src',asset['url'])
        if kind=='image': page.wait_for_function('(selector)=>document.querySelector(selector)?.naturalWidth>0',arg='.el-dialog img')
        else:
            expect(media).to_have_attribute('controls','')
            media.evaluate("(media)=>Promise.race([media.play(),new Promise((_,reject)=>setTimeout(()=>reject(new Error('Media playback timed out')),5000))])")
            assert media.evaluate('(media)=>media.readyState>=2 && !media.error')
            media.evaluate('(media)=>media.pause()')
        page.screenshot(path=str(ARTIFACTS/f'real-{kind}-preview.png'),full_page=True)
        dialog.locator('button.el-dialog__headerbtn').click()
        card.get_by_role('button',name='复制引用').click()
        assert page.evaluate('navigator.clipboard.readText()')==f"material://{asset['id']}"
        card.get_by_role('button',name='插入正文').click()
        expect(page.get_by_text('已插入当前知识点正文',exact=True).last).to_be_visible()
        if kind=='image': expect(page.locator('.reader-body img')).to_have_attribute('src',asset['url'])
        else: expect(page.locator('.reader-body')).to_contain_text('Real '+kind+' description')
        # Audio/video material links intentionally render as text, not arbitrary navigations.
        saved=page.request.get(base+f'/api/v1/courses/{cid}').json()['data']
        point_id=saved['chapters'][0]['knowledgePoints'][0]['id']
        content=page.request.get(base+f'/api/v1/knowledge-points/{point_id}').json()['data']['content']
        assert f"material://{asset['id']}" in content
    page.reload()
    expect(page.locator('.material-card')).to_have_count(3)
    for asset in assets:
        assert page.request.get(base+f"/api/v1/courses/{foreign['id']}/materials/{asset['id']}/content").status==404
    expect(page.locator('.el-message')).to_have_count(0)
    page.screenshot(path=str(ARTIFACTS/'real-materials.png'),full_page=True)
    for asset in assets:
        card=page.locator('.material-card').filter(has_text=asset['fileName'])
        card.get_by_role('button',name='删除',exact=True).click()
        with page.expect_response(lambda response: response.request.method=='DELETE' and response.url.endswith(f"/courses/{cid}/materials/{asset['id']}")) as removed:
            page.get_by_role('dialog').get_by_role('button',name='删除',exact=True).click()
        assert removed.value.ok,removed.value.text()
        expect(card).to_have_count(0)
        assert page.request.get(base+asset['url']).status==404
        if asset['kind']=='image': expect(page.locator('.reader-body')).to_contain_text('素材不可用')
    page.reload()
    expect(page.locator('.material-card')).to_have_count(0)
    expect(page.locator('.reader-body')).to_contain_text('素材不可用')
    report['realMaterials']={'courseId':cid,'assets':[{'id':a['id'],'kind':a['kind'],'url':a['url']} for a in assets],
                             'http':'unmocked; image/audio/video upload, preview, copy/use, refresh, cross-course denial, delete/404',
                             'providerCalls':0}


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        return sock.getsockname()[1]


def wait_ready(process, url, log):
    for _ in range(200):
        if process.poll() is not None: raise RuntimeError(log.read_text(encoding='utf-8',errors='replace'))
        try:
            urllib.request.urlopen(url,timeout=1).close()
            return
        except Exception: time.sleep(.1)
    raise TimeoutError('Server startup timeout: '+url)


def main():
    import tempfile
    port=free_port();api_port=free_port()
    base=f'http://127.0.0.1:{port}'
    data=Path(tempfile.mkdtemp(prefix='isolated-api-',dir=ARTIFACTS))
    env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PYTHONIOENCODING':'utf-8',
         'MASTERY_LAB_DATA_DIR':str(data),'MASTERY_LAB_DATABASE_URL':'sqlite:///'+(data/'qa.db').as_posix(),
         'MASTERY_LAB_PROXY_PORT':str(api_port)}
    logs=[];processes=[]
    flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
    try:
        api_log=(ARTIFACTS/'api.log').open('w',encoding='utf-8');logs.append(api_log)
        api=subprocess.Popen([str(ROOT/'apps/api/.venv/Scripts/python.exe'),'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(api_port)],
            cwd=ROOT/'apps/api',env=env,stdout=api_log,stderr=subprocess.STDOUT,creationflags=flags)
        processes.append(api)
        wait_ready(api,f'http://127.0.0.1:{api_port}/api/v1/health',ARTIFACTS/'api.log')
        log=(ARTIFACTS/'vite.log').open('w',encoding='utf-8');logs.append(log)
        proc=subprocess.Popen(['node',str(ROOT/'apps/web/node_modules/vite/bin/vite.js'),'--host','127.0.0.1','--port',str(port)],
            cwd=ROOT/'apps/web',env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=flags)
        processes.append(proc)
        wait_ready(proc,base+'/tests/p17.html',ARTIFACTS/'vite.log')
        with sync_playwright() as p:
            chrome = resolve_chromium_executable(p)
            browser=p.chromium.launch(executable_path=chrome, headless=True)
            page=browser.new_page(viewport={'width':1440,'height':900}, permissions=['clipboard-read','clipboard-write'])
            page.on('pageerror', lambda error: report['pageErrors'].append(str(error)))
            renderer_tests(page, base)
            app_tests(page, base)
            page.close()
            page=browser.new_page(viewport={'width':1440,'height':900}, permissions=['clipboard-read','clipboard-write'])
            page.on('pageerror', lambda error: report['pageErrors'].append(str(error)))
            run_test('REAL local API + full app image/audio/video material lifecycle (no HTTP mocks)',lambda:real_material_tests(page,base))
            browser.close()
        run_test('browser serialized answers accepted by actual backend deterministic evaluator',evaluator_checks)
    finally:
        for process in reversed(processes):
            process.terminate();process.wait(timeout=10)
        for log in logs: log.close()
        (ARTIFACTS/'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    assert not report['failed'], f"{len(report['failed'])} tests failed"
    assert not report['pageErrors'], report['pageErrors']

if __name__=='__main__': main()
