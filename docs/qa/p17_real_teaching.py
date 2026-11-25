"""P1.7-E bounded, opt-in real-model QA (Windows DPAPI).

Default: read-only readiness; SELECT only ModelConfig from source SQLite mode=ro.
Offline: python docs/qa/p17_real_teaching.py --self-test
Preflight: python docs/qa/p17_real_teaching.py --readiness
Future authorized API run: python docs/qa/p17_real_teaching.py --confirm-real --api-only --max-requests 60
Uses the SAME production v2 pipeline. --api-only is diagnostic, never a full
E2E pass. BrowserDriver implements actual Vue operations/SSE/screenshots and has
offline-only verification. Real-model browser path remains UNRUN; P1.7-E is
NOT_COMPLETED. No screenshots are fabricated. Failed operations are NOT retried.

Each run creates gitignored docs/qa/mastery-p17-<timestamp>-<uuid>/.
Only evidence/ is sanitized/exportable. private/ contains the isolated DB with
DPAPI ciphertext and private provider configuration; NEVER distribute private/.
No source courses/messages/files are read, copied, migrated or deleted.
Exact answers come from actual isolated definitions, not independent work.
Open answers are model-simulated students, NOT human mastery validation.
--allow-remote-http separately consents to plaintext credential transmission;
URLs/models are never silently changed. No real run without --confirm-real.
"""
from __future__ import annotations

from contextlib import aclosing, closing, contextmanager
import argparse
import contextvars
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import importlib.util
import ipaddress
import json
import logging
import math
import os
from pathlib import Path
import re
import secrets
import socket
import sqlite3
import struct
import subprocess
import sys
import threading
import time
import unittest
from urllib.parse import urlsplit
from uuid import uuid4
import zlib

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'apps/api'))
DISCLAIMER = ('Automated pipeline QA only; simulated students and internal reference answers. '
              'NOT human/independent mastery validation; no code or physical operation executed.')
CONTEXT = contextvars.ContextVar('p17_request_context', default={})


class QAError(RuntimeError):
    """Only fixed, non-secret diagnostic strings belong in this exception."""


class Redactor:
    def __init__(self, values=()):
        self.values = sorted({str(v) for v in values if v}, key=len, reverse=True)

    def text(self, text):
        text = str(text)
        for value in self.values:
            text = text.replace(value, '[REDACTED]')
        text = re.sub(r'https?://[^\s<>"\)]+', '[URL_REDACTED]', text, flags=re.I)
        text = re.sub(r'(?:dpapi|fernet):v1:[A-Za-z0-9+/=_-]+', '[CIPHER_REDACTED]', text)
        return re.sub(r'(?i)bearer\s+[A-Za-z0-9._~+/=-]+', 'Bearer [REDACTED]', text)

    def clean(self, value):
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                normalized = re.sub('[^a-z]', '', str(key).lower())
                if normalized in {'apikey', 'apikeycipher', 'authorization', 'baseurl', 'token', 'controltoken'}:
                    result[str(key)] = '[REDACTED]'
                else:
                    result[self.text(key)] = self.clean(item)
            return result
        if isinstance(value, (list, tuple)):
            return [self.clean(item) for item in value]
        return self.text(value) if isinstance(value, str) else value


def write_json(path: Path, value, redactor=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps((redactor or Redactor()).clean(value), ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def transport_policy(base_url):
    try:
        url = urlsplit(base_url)
        if url.username or url.password or not url.hostname:
            return 'blocked-invalid-url'
        if url.scheme == 'https':
            return 'https'
        if url.scheme != 'http':
            return 'blocked-invalid-url'
        loopback = url.hostname.lower() == 'localhost'
        try:
            loopback = loopback or ipaddress.ip_address(url.hostname).is_loopback
        except ValueError:
            pass
        return 'loopback-http' if loopback else 'blocked-remote-http'
    except ValueError:
        return 'blocked-invalid-url'


@dataclass(repr=False)
class Config:
    id: int
    base_url: str
    model_name: str
    cipher: str
    is_default: bool
    key: str = field(default='', repr=False)

    def redactor(self):
        return Redactor([self.base_url, urlsplit(self.base_url).hostname, self.key, self.cipher, self.model_name])

    def metadata(self):
        return {'available': True, 'sourceModelId': self.id, 'isDefault': bool(self.is_default),
                'modelNamePresent': bool(self.model_name), 'credentialScheme': 'windows-dpapi',
                'credentialDecryptable': bool(self.key), 'transport': transport_policy(self.base_url),
                'privateModelNameAndEndpointOmitted': True}


def load_config(source_root: Path, model_id=None, *, decrypt=True):
    """Do NOT import app.db here: it creates directories on import."""
    path = source_root.resolve() / 'mastery_lab.db'
    if not path.is_file():
        raise QAError('Source model database not found; no file created.')
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        sql = 'SELECT id,base_url,model_name,api_key_cipher,is_default FROM model_configs'
        params = ()
        if model_id is not None:
            sql += ' WHERE id=?'
            params = (model_id,)
        row = db.execute(sql + ' ORDER BY is_default DESC,id LIMIT 1', params).fetchone()
    if not row:
        raise QAError('No configured model found; no real request sent.')
    config = Config(*row)
    if not config.cipher.startswith('dpapi:v1:'):
        raise QAError('Windows DPAPI required; no Fernet key files read or copied.')
    if decrypt:
        if sys.platform != 'win32':
            raise QAError('Original Windows user/DPAPI required.')
        from app.core.security import decrypt_secret
        try:
            config.key = decrypt_secret(config.cipher)
        except Exception:
            raise QAError('Existing Windows credential cannot decrypt in this user/process.') from None
    return config


class Budget:
    def __init__(self, maximum):
        if not 1 <= maximum <= 120:
            raise QAError('Request budget must be between 1 and 120.')
        self.maximum, self.used = maximum, 0
        self.lock = threading.Lock()

    def take(self):
        with self.lock:
            if self.used >= self.maximum:
                raise QAError('Real request budget exhausted; no retry or provider fallback.')
            self.used += 1
            return self.used


def browser_path(explicit=None):
    """Use an installed browser only; never download or change user profiles."""
    if explicit:
        return Path(explicit) if Path(explicit).is_file() else None
    candidates = [Path(os.environ.get('LOCALAPPDATA', '')) / 'ms-playwright']
    for root in candidates:
        for candidate in sorted(root.glob('chromium-*/chrome-win64/chrome.exe'), reverse=True):
            if candidate.is_file():
                return candidate
    for candidate in ('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
                      'C:/Program Files/Google/Chrome/Application/chrome.exe'):
        if Path(candidate).is_file():
            return Path(candidate)
    return None


def browser_harness_implemented():
    """Import/signature check only: no Playwright process, model or source data."""
    import inspect
    try:
        from p17_browser import BrowserDriver
        inspect.signature(BrowserDriver).bind(None, 'contract', HERE, Redactor(), None)
        for name, args in {
            'start': (), 'open_subject': ({},), 'check_supported': (),
            'act': ({}, {}, 'ANSWER', {}, 1), 'capture': ({}, 'shot'),
            'restore': ({},), 'restore_and_archive': ({},), 'close': (),
        }.items():
            inspect.signature(getattr(BrowserDriver, name)).bind(None, *args)
        return True
    except (ImportError, AttributeError, TypeError, ValueError):
        return False


def readiness(args):
    report = {'kind': 'read-only-readiness', 'timestamp': datetime.now(timezone.utc).isoformat(),
              'realRequests': 0, 'sourceAccess': 'SQLite mode=ro; ModelConfig selected columns only',
              'pipelineVersion': 2, 'disclaimer': DISCLAIMER, 'ready': False,
              'browserHarnessImplemented': browser_harness_implemented(),
              'realRunAuthorizedThisRound': False, 'realModelPathValidated': False,
              'p17EStatus': 'NOT_COMPLETED'}
    try:
        config = load_config(args.source_data_root, args.model_id)
        report['model'] = config.metadata()
        policy = report['model']['transport']
        report['frontendBuilt'] = (ROOT / 'apps/web/dist/index.html').is_file()
        report['playwrightInstalled'] = importlib.util.find_spec('playwright') is not None
        # File-only probe: do not create a second Playwright event-loop context.
        report['browserExecutableAvailable'] = browser_path(args.browser_executable) is not None
        report['apiReadyExceptTransportConsent'] = True
        report['realRunAuthorizedThisRound'] = False
        report['p17EStatus'] = 'NOT_COMPLETED'
        report['ready'] = (policy in ('https', 'loopback-http') and report['frontendBuilt']
                           and report['playwrightInstalled'] and report['browserExecutableAvailable']
                           and report['browserHarnessImplemented'])
        if policy == 'blocked-remote-http':
            report['blocker'] = 'Configured provider uses remote HTTP; unchanged. Explicit insecure-transport consent required.'
        elif policy.startswith('blocked'):
            report['blocker'] = 'Configured provider URL is not usable; unchanged.'
        report['networkApprovalStillRequired'] = True
    except Exception as exc:
        report['failure'] = str(exc) if isinstance(exc, QAError) else type(exc).__name__
    write_json(HERE / 'p17-readiness.json', report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['ready'] else 2


def parse_sse(text):
    events, event, data = [], 'message', []
    for line in (text.replace('\r\n', '\n') + '\n\n').split('\n'):
        if not line:
            if data:
                events.append({'event': event, 'data': json.loads('\n'.join(data))})
            event, data = 'message', []
        elif line.startswith('event:'):
            event = line[6:].strip()
        elif line.startswith('data:'):
            data.append(line[5:].lstrip())
    return events


def require_done(events):
    if any(item['event'] == 'error' for item in events):
        raise QAError('Teaching SSE error; actual sanitized events preserved.')
    done = [item['data'] for item in events if item['event'] == 'done']
    if not done or done[-1].get('status') != 'completed':
        raise QAError('Teaching stream did not complete successfully.')
    return done[-1]


def next_action(state):
    if state['currentStage'] == 'NEXT':
        return None
    for action in ('ANSWER', 'CONTINUE', 'START'):
        if action in state['allowedActions']:
            return action
    raise QAError('No normal v2 action; will not regenerate or skip a stage.')


SUBJECTS = (
    {'key': 'python', 'title': 'Python 编程：变量与赋值', 'point': '变量与赋值', 'profile': 'programming',
     'content': 'Python 变量是指向值的名字。赋值不是相等判断。案例 price = 37，quantity = 2，total = price * quantity，print(total) 预期输出 74。代码未实际执行。先讲变量，再展示完整案例，再做赋值和读代码的小任务。'},
    {'key': 'math', 'title': '数学：一元一次方程', 'point': '一元一次方程', 'profile': 'math',
     'content': '一元一次方程 ax + b = c 中 a 不为零。等式两边同时做相同运算保持相等。例题 2x + 3 = 11，两边减3得到2x=8，再除以2得到x=4，代入检验。展示公式与分步推导。用计算题、填空题练习，并评价解题过程。'},
    {'key': 'english', 'title': '英语语法：一般过去时', 'point': '一般过去时', 'profile': 'language',
     'content': '英语语法：一般过去时描述过去发生的动作。规则动词加-ed；go的过去式是went。例句 I visited my friend yesterday. 否定句 I did not visit my friend yesterday. did后使用动词原形。语法填空和句子改写，纠正 I did not went 等错误；情景对话只以文字完成。'},
    {'key': 'mechanical', 'title': '机械设计：齿轮传动基础', 'point': '齿轮传动基础', 'profile': 'practice',
     'content': '机械设计的齿轮传动：外啮合的一对齿轮旋转方向相反。主动轮A有20齿，从动轮B有40齿，传动比 i=nA/nB=zB/zA=2。若A为120转/分，则B为60转/分。图中A是左边小轮，B是右边大轮。讲零件关系、传动原理，提供结构识别或原理分析任务。只有示意图及文字说明，没有真实设备操作或代码运行。'},
)


def gear_png():
    """Authored schematic INPUT fixture, never presented as a UI screenshot."""
    width, height = 640, 320
    scan = bytearray()
    for y in range(height):
        scan.append(0)
        for x in range(width):
            color = (242, 245, 249)
            for cx, cy, radius, teeth, tint in ((200, 160, 62, 20, (30, 110, 180)), (393, 160, 124, 40, (170, 90, 25))):
                dx, dy = x - cx, y - cy
                radius_here = radius + (6 if math.cos(math.atan2(dy, dx) * teeth) > 0 else 0)
                if 12 < math.hypot(dx, dy) < radius_here:
                    color = tint
            scan.extend(color)
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>2I5B', width, height, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(scan)) + chunk(b'IEND', b'')


SUPPORTED_INPUTS = {
    'TEXT_EXPLANATION': {'NONE', 'REFLECTION'}, 'IMAGE_ANALYSIS': {'SHORT_TEXT'},
    'FORMULA_DERIVATION': {'STEPS'}, 'DIAGRAM_WALKTHROUGH': {'HOTSPOT_ORDER', 'NONE'},
    'CODE_DEMO': {'NONE', 'PREDICT_OUTPUT'}, 'MULTIPLE_CHOICE': {'CHOICE'},
    'FILL_IN_BLANK': {'BLANKS'}, 'SHORT_ANSWER': {'SHORT_TEXT'}, 'STEP_ORDERING': {'ORDER'},
    'CALCULATION': {'CALCULATION'}, 'CONVERSATION': {'DIALOGUE'},
    'AUDIO_EXERCISE': {'CHOICE', 'DICTATION'}, 'VIDEO_ANALYSIS': {'TIMESTAMP_ANSWER', 'SHORT_TEXT'},
}


def require_supported(definition):
    if (definition['evaluation']['mode'] == 'MANUAL' or
            definition['interaction']['inputKind'] not in SUPPORTED_INPUTS.get(definition['type'], set())):
        raise QAError('Unsupported task/input/evaluation; cannot use a text fallback.')
    # A text-only simulated student cannot hear audio/watch video honestly.
    if definition['type'] in ('AUDIO_EXERCISE', 'VIDEO_ANALYSIS'):
        raise QAError('Media perception is outside this text-model QA; not fabricated.')


def answer_for(definition, *, wrong=False):
    """Read exact references from ACTUAL isolated DB, never reconstruct public gold."""
    kind = definition['interaction']['inputKind']
    payload = definition['interaction'].get('payload', {})
    mode = definition['evaluation']['mode']
    if mode in ('RUBRIC_AI', 'MANUAL'):
        return None
    values, text = [], ''
    if kind == 'CHOICE':
        values = list(payload['correctOptionIds'])
        if wrong:
            incorrect = [o['id'] for o in payload['options'] if o['id'] not in values]
            if not incorrect:
                raise QAError('Cannot author a guaranteed incorrect selection for this question.')
            values = incorrect[:1]
        text = '、'.join(f'[{v}]' for v in values)
    elif kind == 'BLANKS':
        values = [str(b['acceptedAnswers'][0]) for b in payload['blanks']]
        if wrong:
            values = ['__P17_INCORRECT__' for _ in values]
        text = '；'.join(f"{b['label']}：{v}" for b, v in zip(payload['blanks'], values))
    elif kind in ('ORDER', 'HOTSPOT_ORDER'):
        values = list(payload.get('correctOrder', []))
        if wrong:
            values = list(reversed(values))
        text = '、'.join(f'[{v}]' for v in values)
    elif mode == 'NONE':
        text, values = '已阅读当前内容', ['已阅读当前内容']
    else:
        raw = next((payload[k] for k in ('acceptedAnswers', 'correctAnswer', 'answer', 'expectedOutput', 'value')
                    if k in payload and payload[k] not in (None, '', [])), None)
        if raw is None:
            raise QAError('Actual activity lacks an exact reference; do not reconstruct a gold answer.')
        text = str(raw[0] if isinstance(raw, list) else raw)
        if wrong:
            text = str(float(text) + max(1000, abs(float(text)) + 1000)) if mode == 'NUMERIC' else '__P17_INCORRECT__'
        values = [text]
        if kind == 'CALCULATION':
            text = '答案：' + text
    if not text:
        raise QAError('Exact reference cannot be serialized for this activity.')
    return {'text': text, 'values': values, 'inputKind': kind,
            'provenance': 'authored-incorrect-evaluator-branch' if wrong else 'isolated-DB-exact-reference',
            'humanMasteryEvidence': False}


def isolated_rows(run_dir, table, sid):
    allowed = {'teaching_operations', 'teaching_activity_instances', 'teaching_events', 'teaching_evaluations', 'chat_messages'}
    if table not in allowed:
        raise QAError('Only allowlisted isolated teaching tables can be exported.')
    path = checked_run_dir(run_dir) / 'private/mastery_lab.db'
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA query_only=ON')
        return [dict(row) for row in db.execute(f'SELECT * FROM {table} WHERE session_id=? ORDER BY id', (sid,))]


def checked_run_dir(path):
    path = Path(path).resolve()
    if path.parent != HERE or not path.name.startswith('mastery-p17-') or not (path / 'owner.json').is_file():
        raise QAError('QA state must be a marked docs/qa/mastery-p17-* directory.')
    if json.loads((path / 'owner.json').read_text(encoding='utf-8')).get('kind') != 'p17-isolated-qa':
        raise QAError('Invalid QA ownership marker.')
    if (path / 'private').resolve() != path / 'private':
        raise QAError('Private QA directory must not be a link to user data.')
    return path


def configure_isolation(run_dir):
    private = checked_run_dir(run_dir) / 'private'
    os.environ['MASTERY_LAB_DATA_DIR'] = str(private)
    os.environ['MASTERY_LAB_DATABASE_URL'] = 'sqlite:///' + (private / 'mastery_lab.db').as_posix()
    os.environ['MASTERY_LAB_TEACHING_PIPELINE_VERSION'] = '2'
    os.environ['MASTERY_LAB_HOST'] = '127.0.0.1'
    os.environ['MASTERY_LAB_LOG_LEVEL'] = 'critical'


def install_audit(config, run_dir, budget):
    """Observe the existing one-request low-level stream, never substitute output."""
    from app.services import llm_client
    original = llm_client._stream_chat
    redact = config.redactor()

    async def observed(**kwargs):
        try:
            number = budget.take()
        except QAError as exc:
            raise llm_client.LLMStreamError(str(exc)) from None
        if (kwargs['base_url'] != config.base_url or kwargs['model_name'] != config.model_name
                or kwargs['api_key'] != config.key):
            raise llm_client.LLMStreamError('QA configured model mismatch; request blocked.')
        item = {'number': number, 'timestamp': datetime.now(timezone.utc).isoformat(),
                'context': CONTEXT.get(), 'messages': kwargs['messages'],
                'temperature': kwargs.get('temperature', 0.6), 'maxTokens': kwargs.get('max_tokens'),
                'provider': 'actual-configured-model', 'responseText': '', 'completed': False}
        path = run_dir / 'evidence' / f'request-{number:03}.json'
        write_json(path, item, redact)
        started, parts = time.monotonic(), []
        try:
            async with aclosing(original(**kwargs)) as stream:
                async for chunk in stream:
                    parts.append(chunk)
                    yield chunk
            item['completed'] = True
        except BaseException as exc:
            item['failure'] = type(exc).__name__
            item['httpStatus'] = getattr(exc, 'http_status', None)
            raise
        finally:
            item['responseText'] = ''.join(parts)
            item['latencyMs'] = round((time.monotonic() - started) * 1000)
            raw = re.sub(r'^```(?:json)?\s*|\s*```$', '', item['responseText'].strip())
            try:
                item['actualStructuredResponse'] = json.loads(raw)
            except ValueError:
                item['actualStructuredResponse'] = None
            write_json(path, item, redact)
    llm_client._stream_chat = observed


def serve(args):
    """Child entry: actual FastAPI + built SPA, no mock teacher endpoint."""
    run_dir = checked_run_dir(args.run_dir)
    configure_isolation(run_dir)  # BEFORE app.db, app.main, migrations.
    logging.disable(logging.CRITICAL)  # No provider/httpx traceback logging.
    token = os.environ.get('P17_CONTROL_TOKEN', '')
    if not token or not args.confirm_real:
        raise QAError('QA server needs private control token and --confirm-real.')
    config = load_config(args.source_data_root, args.model_id)
    policy = transport_policy(config.base_url)
    if policy.startswith('blocked') and not (policy == 'blocked-remote-http' and args.allow_remote_http):
        raise QAError('Configured transport blocked; no alternate endpoint will be used.')
    if (run_dir / 'private/mastery_lab.db').exists():
        raise QAError('Refusing to reuse a database; each run must start fresh.')
    from app.core.config import settings
    from app.db import SessionLocal, init_db
    from app.db.models import ModelConfig, TeachingProgress
    from app.main import create_app
    from app.services import activities, llm_client
    from fastapi import Request
    from fastapi.responses import FileResponse, JSONResponse
    import uvicorn

    assert settings.data_dir.resolve() == run_dir / 'private'
    assert settings.teaching_pipeline_version == 2
    init_db()
    with SessionLocal() as db:
        db.add(ModelConfig(name='P1.7 actual configured model', model_name=config.model_name,
                           base_url=config.base_url, api_key_cipher=config.cipher,
                           api_key_hint='****', api_key_scheme='windows-dpapi', is_default=True))
        db.commit()
    budget = Budget(args.max_requests)
    install_audit(config, run_dir, budget)
    app, redact, action_count = create_app(), config.redactor(), 0

    @app.middleware('http')
    async def guard(request, call_next):
        nonlocal action_count
        if not secrets.compare_digest(request.headers.get('x-p17-token', ''), token):
            return JSONResponse({'error': 'QA token required'}, status_code=403)
        path = request.url.path
        if request.method != 'GET' and (path.startswith('/api/v1/models') or re.search(r'/sessions/\d+/(start|messages|regenerate)$', path)):
            return JSONResponse({'error': 'QA only permits v2 teaching actions'}, status_code=403)
        if path.endswith('/teaching/actions'):
            action_count += 1
            if action_count > args.max_actions * 4:
                return JSONResponse({'error': 'Total teaching action budget exhausted'}, status_code=429)
        context = CONTEXT.set({'purpose': 'teacher', 'path': path})
        try:
            return await call_next(request)
        finally:
            CONTEXT.reset(context)

    @app.get('/qa/p17/status')
    def qa_status():
        return {'runId': run_dir.name, 'pipelineVersion': 2, 'realRequests': budget.used,
                'maxRequests': budget.maximum, 'actions': action_count, 'model': config.metadata()}

    @app.post('/qa/p17/student/{sid}')
    async def simulated_student(sid: int):
        with SessionLocal() as db:
            progress = db.get(TeachingProgress, sid)
            if not progress:
                return JSONResponse({'error': 'No teaching progress'}, status_code=404)
            definition = activities.current_definition(db, progress)
            if not definition or definition.evaluation.mode != 'RUBRIC_AI':
                return JSONResponse({'error': 'Only actual RUBRIC_AI tasks are simulated'}, status_code=409)
            public = activities.current_activity_payload(db, progress)['definition']
            messages = [
                {'role': 'system', 'content': '你是自动化QA中的模拟学生，不是真人，不是老师或评卷人。回答眼前的实际任务，不要评价自己，不要声称运行代码或操作设备。只输出答案正文，最多3000字；推导请每步一行。'},
                {'role': 'user', 'content': json.dumps({'question': progress.current_question,
                    'task': {'type': public['type'], 'content': public.get('content', []),
                             'interaction': public['interaction']}}, ensure_ascii=False)},
            ]
        context = CONTEXT.set({'purpose': 'simulated-student-NOT-human', 'sessionId': sid})
        try:
            parts = []
            async with aclosing(llm_client.stream_chat(base_url=config.base_url, model_name=config.model_name,
                    api_key=config.key, messages=messages, temperature=0, max_tokens=1600)) as stream:
                async for chunk in stream:
                    parts.append(chunk)
            text = ''.join(parts).strip()
            if not text or len(text) > 8000:
                raise QAError('Simulated student output empty or exceeds answer limit.')
            return {'text': redact.text(text), 'values': [redact.text(text)],
                    'inputKind': definition.interaction.input_kind,
                    'provenance': 'actual-model-simulated-student-no-gold', 'humanMasteryEvidence': False}
        except Exception as exc:
            return JSONResponse({'error': type(exc).__name__}, status_code=502)
        finally:
            CONTEXT.reset(context)

    app.router.routes[:] = [route for route in app.router.routes if getattr(route, 'path', None) != '/']
    dist = (ROOT / 'apps/web/dist').resolve()

    @app.get('/{path:path}', include_in_schema=False)
    def frontend(path: str):
        candidate = (dist / path).resolve()
        if not candidate.is_relative_to(dist):
            return JSONResponse({'error': 'Invalid path'}, status_code=404)
        return FileResponse(candidate if candidate.is_file() else dist / 'index.html')

    uvicorn.run(app, host='127.0.0.1', port=args.port, log_config=None, access_log=False)


class Client:
    def __init__(self, base, token):
        import httpx
        self.base = base
        self.http = httpx.Client(base_url=base, headers={'X-P17-Token': token}, timeout=300, trust_env=False)

    def request(self, method, path, **kwargs):
        response = self.http.request(method, path, **kwargs)
        if response.status_code >= 400:
            raise QAError(f'Local QA API failed: HTTP {response.status_code}.')
        result = response.json()
        if 'code' in result:
            if result['code'] != 0:
                raise QAError('Local API returned a nonzero application code.')
            return result.get('data')
        return result

    def get(self, path):
        return self.request('GET', path)

    def post(self, path, **kwargs):
        return self.request('POST', path, **kwargs)

    def state(self, sid):
        return self.get(f'/api/v1/classroom/sessions/{sid}/teaching')

    def action(self, sid, state, action, answer=None):
        payload = {'requestId': str(uuid4()), 'expectedRevision': state['revision'], 'action': action,
                   'content': answer['text'] if answer else ''}
        if answer and state.get('currentActivity'):
            payload['activityId'] = state['currentActivity']['id']
        response = self.http.post(f'/api/v1/classroom/sessions/{sid}/teaching/actions', json=payload)
        if response.status_code != 200:
            raise QAError(f'Teaching HTTP {response.status_code}; no automatic retry.')
        return parse_sse(response.text)


def create_run():
    directory = HERE / ('mastery-p17-' + datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid4().hex[:8])
    directory.mkdir()
    write_json(directory / 'owner.json', {'kind': 'p17-isolated-qa', 'disclaimer': DISCLAIMER})
    (directory / 'private').mkdir()
    (directory / 'evidence').mkdir()
    return directory


@contextmanager
def server_process(args, run_dir):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    token = secrets.token_urlsafe(32)
    env = os.environ.copy()
    env['P17_CONTROL_TOKEN'], env['PYTHONIOENCODING'] = token, 'utf-8'
    cmd = [sys.executable, str(Path(__file__).resolve()), '--serve', '--confirm-real', '--run-dir', str(run_dir),
           '--source-data-root', str(args.source_data_root.resolve()), '--port', str(port),
           '--max-requests', str(args.max_requests), '--max-actions', str(args.max_actions)]
    if args.model_id is not None:
        cmd += ['--model-id', str(args.model_id)]
    if args.allow_remote_http:
        cmd += ['--allow-remote-http']
    client, process = Client(f'http://127.0.0.1:{port}', token), None
    try:
        with (run_dir / 'evidence/server.log').open('w', encoding='utf-8') as log:
            process = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log, stderr=log,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise QAError('Isolated server exited; inspect sanitized server.log.')
                try:
                    status = client.get('/qa/p17/status')
                    if status['runId'] == run_dir.name and status['pipelineVersion'] == 2:
                        break
                except Exception:
                    pass
                time.sleep(0.15)
            else:
                raise QAError('Isolated server startup timeout.')
            yield client, token
    finally:
        client.http.close()
        if process and process.poll() is None:
            process.terminate()  # only the child this context created
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def seed_subject(client, spec):
    material = f"# {spec['title']}\n\n## {spec['point']}\n\n{spec['content']}\n"
    course = client.post('/api/v1/courses/upload', files={'file': (f"p17-{spec['key']}.md", material.encode(), 'text/markdown')})
    cid = course['id']
    course = client.post(f'/api/v1/courses/{cid}/confirm')
    points = [p for ch in course['chapters'] for p in ch['knowledgePoints']]
    if len(points) != 1:
        raise QAError('QA fixture must import exactly one knowledge point.')
    material_id = None
    if spec['key'] == 'mechanical':
        asset = client.post(f'/api/v1/courses/{cid}/materials',
            files={'file': ('p17-gears.png', gear_png(), 'image/png')},
            data={'caption': 'QA原创示意图：左侧蓝色小齿轮A（20齿），右侧棕色大齿轮B（40齿），两轮外啮合。A主动，B从动，转向相反。示意图非精确加工图；仅文字描述提供给模型，不声称模型具有图像理解能力。'})
        material_id = asset['id']
    session = client.post('/api/v1/classroom/sessions', json={'courseId': cid, 'knowledgePointId': points[0]['id']})
    activity = client.post('/api/v1/learning/activities/start', json={'courseId': cid, 'knowledgePointId': points[0]['id'], 'sessionId': session['id']})
    return {'subject': spec['key'], 'courseId': cid, 'pointId': points[0]['id'], 'sessionId': session['id'],
            'learningActivityId': activity['id'], 'materialId': material_id, 'steps': [], 'checks': {},
            'failures': [], 'screenshots': [], 'passed': False, 'disclaimer': DISCLAIMER}


def archive_subject(client, run_dir, item, redact):
    sid, cid, pid = item['sessionId'], item['courseId'], item['pointId']
    evidence = {}
    paths = {'state': f'/classroom/sessions/{sid}/teaching', 'events': f'/classroom/sessions/{sid}/teaching/events',
             'activities': f'/classroom/sessions/{sid}/teaching/activities', 'session': f'/classroom/sessions/{sid}',
             'history': f'/learning/history?courseId={cid}&pointId={pid}',
             'mastery': f'/learning/mastery?courseId={cid}', 'mistakes': f'/learning/mistakes?courseId={cid}',
             'breakpoint': f'/learning/sessions/{sid}/breakpoint', 'report': f'/learning/report?courseId={cid}'}
    for key, path in paths.items():
        try:
            evidence[key] = client.get('/api/v1' + path)
        except Exception as exc:
            evidence[key] = {'captureFailure': type(exc).__name__}
            item['failures'].append('archive:' + key)
    for table in ('teaching_operations', 'teaching_activity_instances', 'chat_messages', 'teaching_events', 'teaching_evaluations'):
        try:
            evidence[table] = isolated_rows(run_dir, table, sid)
        except Exception as exc:
            item['failures'].append('internal-archive:' + table + ':' + type(exc).__name__)
    evidence['historyDetails'] = []
    for row in evidence.get('history', {}).get('items', []):
        try:
            evidence['historyDetails'].append(client.get(f"/api/v1/learning/history/{row['id']}"))
        except Exception as exc:
            item['failures'].append('history-detail:' + type(exc).__name__)
    write_json(run_dir / 'evidence' / f"{item['subject']}-archive.json", evidence, redact)
    return evidence


def verify_subject(item, evidence):
    state, events = evidence.get('state', {}), evidence.get('events', {})
    activities = evidence.get('teaching_activity_instances', [])
    checks = item['checks']
    checks['sameV2Pipeline'] = state.get('pipelineVersion') == 2
    checks['finishedAtNEXT'] = state.get('currentStage') == 'NEXT'
    checks['verified'] = state.get('verificationResult') == 'PASSED'
    checks['lessonBeforeTasks'] = all(s in state.get('completedStages', []) for s in ('UNDERSTAND', 'TEACH', 'DEMONSTRATE'))
    checks['actualActivitiesPersisted'] = len(activities) >= 4
    checks['actualEvaluationsPersisted'] = len(events.get('evaluations', [])) >= 4
    checks['archivePersisted'] = bool(evidence.get('history', {}).get('items'))
    checks['allActivitiesHaveActualStructuredDefinitions'] = bool(activities) and all(json.loads(a['definition_json']).get('type') for a in activities)
    if item['subject'] in ('math', 'english'):
        checks['wrongAnswerBranchPersisted'] = bool(item.get('wrongAnswerObserved')) and bool(evidence.get('mistakes', {}).get('items'))
    types = {a['activity_type'] for a in activities}
    expected = {'python': {'CODE_DEMO', 'FILL_IN_BLANK', 'SHORT_ANSWER'},
                'math': {'CALCULATION', 'FILL_IN_BLANK', 'FORMULA_DERIVATION'},
                'english': {'FILL_IN_BLANK', 'CONVERSATION'},
                'mechanical': {'IMAGE_ANALYSIS', 'DIAGRAM_WALKTHROUGH', 'SHORT_ANSWER', 'STEP_ORDERING'}}
    checks['subjectRelevantActivityObserved'] = bool(types & expected[item['subject']])
    if item['subject'] == 'mechanical':
        mid = item['materialId']
        checks['actualMaterialReferenced'] = any(
            f'"materialId":{mid}' in a['definition_json'].replace(' ', '') or f'material://{mid}' in a['definition_json']
            for a in activities)
    item['activityTypes'] = sorted(types)
    item['passed'] = all(checks.values()) and not item['failures']


def run_subject(args, client, run_dir, spec, redact, browser=None):
    try:
        item = seed_subject(client, spec)
    except Exception as exc:
        item = {'subject': spec['key'], 'passed': False, 'failures': ['seed:' + (str(exc) if isinstance(exc, QAError) else type(exc).__name__)]}
        write_json(run_dir / 'evidence' / f"{spec['key']}-flow.json", item, redact)
        return item
    sid = item['sessionId']
    try:
        if browser:
            browser.open_subject(item)
        for index in range(args.max_actions):
            state = client.state(sid)
            if state.get('pipelineVersion') != 2:
                raise QAError('Wrong pipeline version; never silently fall back to v1.')
            if state.get('errorMessage') or state.get('stageStatus') == 'BLOCKED':
                raise QAError('Teaching generation blocked; no retry or synthetic activity.')
            action = next_action(state)
            if action is None:
                break
            answer, wrong = None, False
            if action == 'ANSWER':
                current = state.get('currentActivity')
                if not current:
                    raise QAError('v2 task missing currentActivity; no legacy text fallback.')
                rows = isolated_rows(run_dir, 'teaching_activity_instances', sid)
                record = next(row for row in rows if row['id'] == current['id'])
                definition = json.loads(record['definition_json'])
                require_supported(definition)
                if browser:
                    browser.check_supported()
                wrong = spec['key'] in ('math', 'english') and not item.get('wrongAnswerAttempted')
                answer = answer_for(definition, wrong=wrong)
                if answer is None:
                    if wrong:
                        text = ('等式只在左边改变就能保持相等，任何方程答案都是999。' if spec['key'] == 'math'
                                else 'Yesterday I go to school. I did not went there. did 后必须用过去式。')
                        answer = {'text': text, 'values': [text], 'inputKind': definition['interaction']['inputKind'],
                                  'provenance': 'authored-deliberate-misconception', 'humanMasteryEvidence': False}
                    else:
                        answer = client.post(f'/qa/p17/student/{sid}')
                if wrong:
                    item['wrongAnswerAttempted'] = True
            step = {'index': index + 1, 'before': state, 'action': action, 'answer': answer}
            item['steps'].append(step)
            write_json(run_dir / 'evidence' / f"{spec['key']}-flow.json", item, redact)
            if browser:
                events = browser.act(item, state, action, answer, index + 1)
            else:
                events = client.action(sid, state, action, answer)
            step['sseEvents'] = events
            done = require_done(events)
            step['after'] = done.get('teaching', client.state(sid))
            if wrong:
                evaluations = client.get(f'/api/v1/classroom/sessions/{sid}/teaching/events')['evaluations']
                verdict = evaluations[-1]['result']['evaluation'] if evaluations else ''
                item['wrongAnswerObserved'] = verdict in ('INCORRECT', 'FAILED', 'PARTIAL', 'NEEDS_REVIEW')
                if not item['wrongAnswerObserved']:
                    raise QAError('Deliberately wrong answer was not rejected; evidence preserved.')
            if browser:
                browser.capture(item, f"{index + 1:02}-{state['currentStage'].lower()}-{'wrong-feedback' if wrong else action.lower()}")
            write_json(run_dir / 'evidence' / f"{spec['key']}-flow.json", item, redact)
        else:
            raise QAError('Per-subject action budget exhausted; finite run stopped.')
    except Exception as exc:
        item['failures'].append(str(exc) if isinstance(exc, QAError) else type(exc).__name__)
        if browser:
            try:
                browser.capture(item, 'failure')
            except Exception as shot_error:
                item['failures'].append('failure-screenshot:' + type(shot_error).__name__)
    finally:
        try:
            client.post(f"/api/v1/learning/activities/{item['learningActivityId']}/finish",
                        json={'result': 'finished', 'reason': 'p17_automated_qa'})
        except Exception as exc:
            item['failures'].append('finish:' + type(exc).__name__)
        evidence = archive_subject(client, run_dir, item, redact)
        verify_subject(item, evidence)
        if browser:
            try:
                browser.restore_and_archive(item)
            except Exception as exc:
                item['failures'].append('browser-restore:' + type(exc).__name__)
                item['passed'] = False
        write_json(run_dir / 'evidence' / f"{spec['key']}-flow.json", item, redact)
    return item


def run(args):
    if not args.confirm_real:
        return readiness(args)
    if not 1 <= args.max_actions <= 40:
        raise QAError('Action budget must be between 1 and 40 per subject.')
    Budget(args.max_requests)
    if not args.api_only and not (HERE / 'p17_browser.py').is_file():
        raise QAError('Browser driver not delivered; use --api-only only after explicit authorization. No request sent.')
    config = load_config(args.source_data_root, args.model_id)
    policy = transport_policy(config.base_url)
    if policy.startswith('blocked') and not (policy == 'blocked-remote-http' and args.allow_remote_http):
        raise QAError('Configured transport blocked; check readiness. No silent provider change or URL upgrade.')
    if not args.api_only and not (ROOT / 'apps/web/dist/index.html').is_file():
        raise QAError('Build apps/web first; no synthetic UI is provided.')
    redact, run_dir = config.redactor(), create_run()
    report = {'kind': 'actual-configured-model-v2-four-subject', 'runId': run_dir.name,
              'timestamp': datetime.now(timezone.utc).isoformat(), 'disclaimer': DISCLAIMER,
              'model': config.metadata(), 'subjects': [], 'passed': False, 'failures': [],
              'realRequests': 0, 'maxRequests': args.max_requests, 'maxActionsPerSubject': args.max_actions,
              'browserEnabled': not args.api_only, 'humanMasteryValidated': False,
              'frontendIndexSha256': (hashlib.sha256((ROOT / 'apps/web/dist/index.html').read_bytes()).hexdigest()
                                      if not args.api_only else None),
              'sourceIsolation': 'Only ModelConfig columns read mode=ro; source never opened by app DB; no source courses read',
              'transportConsent': bool(args.allow_remote_http)}
    browser = None
    try:
        with server_process(args, run_dir) as (client, token):
            if not args.api_only:
                from p17_browser import BrowserDriver
                browser = BrowserDriver(client, token, run_dir, redact, args.browser_executable)
                browser.start()
            try:
                for spec in SUBJECTS:
                    item = run_subject(args, client, run_dir, spec, redact, browser)
                    report['subjects'].append(item)
                    report['realRequests'] = client.get('/qa/p17/status')['realRequests']
                    write_json(run_dir / 'evidence/summary.json', report, redact)
                    print(f"{spec['key']}: {'PASS' if item['passed'] else 'FAIL'}; real requests={report['realRequests']}", flush=True)
                    if report['realRequests'] >= args.max_requests:
                        report['failures'].append('Global request budget exhausted; remaining subjects not run.')
                        break
            finally:
                if browser:
                    browser.close()
                    report['browser'] = browser.report
            report['realRequests'] = client.get('/qa/p17/status')['realRequests']
        report['apiPassed'] = len(report['subjects']) == 4 and all(s['passed'] for s in report['subjects']) and not report['failures']
        report['passed'] = (len(report['subjects']) == 4 and all(s['passed'] for s in report['subjects'])
                            and not report['failures'] and not args.api_only
                            and not report.get('browser', {}).get('pageErrors'))
    except Exception as exc:
        report['failures'].append(str(exc) if isinstance(exc, QAError) else type(exc).__name__)
    finally:
        report['notRunSubjects'] = [s['key'] for s in SUBJECTS if s['key'] not in {r['subject'] for r in report['subjects']}]
        report['realRequests'] = len(list((run_dir / 'evidence').glob('request-*.json')))
        write_json(run_dir / 'evidence/summary.json', report, redact)
        write_json(HERE / 'p17-real-summary.json', {'runId': run_dir.name, 'passed': report['passed'],
                   'realRequests': report['realRequests'], 'failures': report['failures'],
                   'evidence': f'{run_dir.name}/evidence/summary.json'}, redact)
        print(f"Evidence: docs/qa/{run_dir.name}/evidence/summary.json")
        print('Private QA DB is retained separately; do not distribute private/.')
    return 0 if report['passed'] else 1


def self_test():
    class Contracts(unittest.TestCase):
        def test_browser_driver_import_and_contract(self):
            self.assertTrue(browser_harness_implemented())

        def test_sanitizer_removes_private_values(self):
            redact = Redactor(['secret-token', 'https://private.example/v1'])
            value = redact.clean({'messages': [{'content': 'secret-token https://private.example/v1'}],
                                  'api_key_cipher': 'dpapi:v1:abcdef', 'Authorization': 'Bearer abc'})
            for secret in ('secret-token', 'private.example', 'abcdef', 'Bearer abc'):
                self.assertNotIn(secret, str(value))

        def test_no_silent_http_upgrade(self):
            self.assertEqual(transport_policy('http://remote.example/v1'), 'blocked-remote-http')
            self.assertEqual(transport_policy('http://127.0.0.1:8000/v1'), 'loopback-http')
            self.assertEqual(transport_policy('https://remote.example/v1'), 'https')
            self.assertEqual(transport_policy('https://name:password@remote.example'), 'blocked-invalid-url')

        def test_finite_budget(self):
            budget = Budget(2)
            self.assertEqual(budget.take(), 1)
            self.assertEqual(budget.take(), 2)
            with self.assertRaises(QAError):
                budget.take()

        def test_sse_errors_are_not_success(self):
            with self.assertRaises(QAError):
                require_done(parse_sse('event: error\ndata: {"message":"failed"}\n\n'))
            done = parse_sse('event: done\r\ndata: {"status":"completed"}\r\n\r\n')
            self.assertEqual(require_done(done)['status'], 'completed')

        def test_one_common_v2_decision(self):
            self.assertEqual(next_action({'currentStage': 'TEACH', 'allowedActions': ['CONTINUE']}), 'CONTINUE')
            self.assertEqual(next_action({'currentStage': 'VERIFY', 'allowedActions': ['ANSWER']}), 'ANSWER')
            self.assertIsNone(next_action({'currentStage': 'NEXT', 'allowedActions': ['NEXT']}))

        def test_exact_answer_and_wrong_branch(self):
            definition = {'interaction': {'inputKind': 'BLANKS', 'payload': {
                'blanks': [{'id': 'a', 'label': 'verb', 'acceptedAnswers': ['went']}]}}, 'evaluation': {'mode': 'NORMALIZED'}}
            self.assertEqual(answer_for(definition)['text'], 'verb：went')
            self.assertNotEqual(answer_for(definition, wrong=True)['text'], 'verb：went')
            definition['evaluation']['mode'] = 'RUBRIC_AI'
            self.assertIsNone(answer_for(definition))

        def test_source_only_model_columns(self):
            import tempfile
            with tempfile.TemporaryDirectory(prefix='p17-contract-') as folder:
                path = Path(folder) / 'mastery_lab.db'
                with closing(sqlite3.connect(path)) as db:
                    db.execute('CREATE TABLE model_configs(id,base_url,model_name,api_key_cipher,is_default)')
                    db.execute("INSERT INTO model_configs VALUES(1,'https://invalid.example/v1','fixture','dpapi:v1:not-real',1)")
                    db.commit()
                before = path.read_bytes()
                config = load_config(Path(folder), decrypt=False)
                self.assertEqual(config.id, 1)
                self.assertEqual(before, path.read_bytes())
                self.assertNotIn('fixture', repr(config))

        def test_unsupported_not_a_text_answer(self):
            for kind, interaction in [('PRACTICAL_TASK', 'SHORT_TEXT'), ('UNKNOWN', 'SHORT_TEXT')]:
                with self.assertRaises(QAError):
                    require_supported({'type': kind, 'interaction': {'inputKind': interaction},
                                       'evaluation': {'mode': 'RUBRIC_AI'}})

        def test_z_actual_local_api_seed_archive_no_model_calls(self):
            # Real API/schema contract test. No model config/credential or source DB used.
            from unittest.mock import patch
            run_dir = create_run()
            configure_isolation(run_dir)
            logging.disable(logging.CRITICAL)
            from app.main import create_app
            from fastapi.testclient import TestClient
            from app.services import llm_client
            with patch.object(llm_client, '_stream_chat', side_effect=AssertionError('No model calls in self-test')) as model:
                with TestClient(create_app()) as http:
                    client = object.__new__(Client)
                    client.http = http
                    for spec in SUBJECTS:
                        item = seed_subject(client, spec)
                        state = client.state(item['sessionId'])
                        self.assertEqual(state['pipelineVersion'], 2)
                        evidence = archive_subject(client, run_dir, item, Redactor())
                        self.assertEqual(item['failures'], [])
                        self.assertTrue(evidence['history']['items'])
                    model.assert_not_called()
            write_json(run_dir / 'evidence/offline-contract.json', {'offline': True, 'realRequests': 0, 'passed': True})

        def test_isolation_rejects_user_data(self):
            with self.assertRaises(QAError):
                checked_run_dir(ROOT / 'data')

    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Contracts))
    write_json(HERE / 'p17-self-test.json', {
        'timestamp': datetime.now(timezone.utc).isoformat(), 'kind': 'offline-harness-contract-tests',
        'testsRun': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'passed': result.wasSuccessful(), 'realRequests': 0, 'sourceUserDataAccess': False,
        'browserHarnessImplemented': browser_harness_implemented(),
        'realModelPathValidated': False, 'p17EStatus': 'NOT_COMPLETED',
        'note': 'Real API/schema smoke uses only authored courses in a fresh isolated SQLite; no model credentials.'})
    return 0 if result.wasSuccessful() else 1


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--confirm-real', action='store_true', help='Authorize bounded configured-model requests (charges possible).')
    p.add_argument('--readiness', action='store_true', help='Only ModelConfig SELECT + in-process DPAPI check; no network.')
    p.add_argument('--self-test', action='store_true', help='Offline tooling tests; no real model or source user data.')
    p.add_argument('--source-data-root', type=Path, default=ROOT / 'data')
    p.add_argument('--model-id', type=int, help='Otherwise configured default, then lowest ID.')
    p.add_argument('--max-requests', type=int, default=60, help='All teacher + simulated student calls; hard maximum 120.')
    p.add_argument('--max-actions', type=int, default=26, help='Per subject, maximum 40; no retry of failed operations.')
    p.add_argument('--allow-remote-http', action='store_true', help='Consent to configured remote HTTP (key exposed in transit).')
    p.add_argument('--api-only', action='store_true', help='Diagnostic API flow, no screenshots; cannot pass full acceptance.')
    p.add_argument('--browser-executable', help='Existing Chromium executable; no browser install/download.')
    p.add_argument('--serve', action='store_true', help=argparse.SUPPRESS)
    p.add_argument('--run-dir', type=Path, help=argparse.SUPPRESS)
    p.add_argument('--port', type=int, default=0, help=argparse.SUPPRESS)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.self_test:
            return self_test()
        if args.serve:
            serve(args)
            return 0
        if args.readiness:
            return readiness(args)
        return run(args)
    except Exception as exc:
        print(str(exc) if isinstance(exc, QAError) else 'QA tooling failed: ' + type(exc).__name__)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
