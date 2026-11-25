"""Offline P1.7 driver integration: actual built Vue + FastAPI + isolated SQLite.

No provider, real key, DPAPI, model output or HTTP response mock. The task is
explicitly authored fixture data written through the real state machine. ANSWER
uses the real deterministic evaluator/SSE. Any teacher generation raises before
network (and its actual error SSE is verified). Outbound sockets are loopback-only.
"""
from pathlib import Path
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
import argparse
import hashlib
import json
import logging
import secrets
import socket
import sys
import threading
import time
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import p17_real_teaching as qa
from p17_browser import BrowserDriver


@contextmanager
def loopback_only():
    original, original_ex = socket.socket.connect, socket.socket.connect_ex
    def check(address):
        import ipaddress
        if not isinstance(address, tuple):
            raise AssertionError('Offline test forbids non-IP socket connects')
        try:
            local = ipaddress.ip_address(address[0]).is_loopback
        except ValueError:
            local = address[0] == 'localhost'
        if not local:
            raise AssertionError('Offline test forbids external network')
    def connect(sock, address):
        check(address)
        return original(sock, address)
    def connect_ex(sock, address):
        check(address)
        return original_ex(sock, address)
    with patch.object(socket.socket, 'connect', connect), patch.object(socket.socket, 'connect_ex', connect_ex):
        yield


def authored_task():
    return {'instruction': 'OFFLINE AUTHORED FIXTURE, NOT MODEL OUTPUT. Select both even values.',
            'question': 'Select both even values.', 'rubric': 'Both even values.', 'hint': 'Even numbers divide by two.', 'summary': '',
            'activity': {'type': 'MULTIPLE_CHOICE', 'title': 'OFFLINE driver fixture: even values',
                'content': [{'kind': 'markdown', 'text': 'Authored offline test; no AI teaching has occurred.'}],
                'interaction': {'inputKind': 'CHOICE', 'prompt': 'Select both even values.',
                    'payload': {'multiple': True, 'options': [{'id': 'A', 'label': '2'}, {'id': 'B', 'label': '4'}, {'id': 'C', 'label': '3'}], 'correctOptionIds': ['A', 'B']}},
                'evaluation': {'mode': 'EXACT'}, 'meta': {'generatedBy': 'offline-authored-fixture-not-model'}}}


def run():
    dist = qa.ROOT / 'apps/web/dist'
    if not (dist / 'index.html').is_file():
        raise qa.QAError('Built Vue is required; offline test will not build/change product code.')
    run_dir = qa.create_run()
    qa.configure_isolation(run_dir)  # before all production database imports
    logging.disable(logging.CRITICAL)
    from app.main import create_app
    from app.db import SessionLocal, init_db
    from app.db.models import ModelConfig, TeachingActivityInstance
    from sqlalchemy import select
    from app.schemas.teaching import TeachingAction, TeachingTask
    from app.services import classroom_service, llm_client
    from app.services.teaching_state import TeachingStateMachine
    from app.api.v1 import teaching
    from fastapi.responses import FileResponse, JSONResponse
    import uvicorn

    init_db()
    with SessionLocal() as db:
        db.add(ModelConfig(name='OFFLINE fixture, no provider', model_name='offline-authored-not-ai',
                           base_url='http://127.0.0.1:9', api_key_cipher='', is_default=True))
        db.commit()
    counters = {'blockedGenerationAttempts': 0}
    async def no_model(**kwargs):
        counters['blockedGenerationAttempts'] += 1
        raise llm_client.LLMStreamError('OFFLINE fixture: model generation intentionally disabled; no network.')
        yield ''  # async-generator protocol, never reached or returned as model output

    token = secrets.token_urlsafe(32)
    app = create_app()
    @app.middleware('http')
    async def guard(request, call_next):
        if not secrets.compare_digest(request.headers.get('x-p17-token', ''), token):
            return JSONResponse({'error': 'isolated fixture token required'}, status_code=403)
        return await call_next(request)
    @app.get('/qa/p17/status')
    def status():
        return {'runId': run_dir.name, 'pipelineVersion': 2, 'offline': True, 'realRequests': 0, **counters}
    app.router.routes[:] = [r for r in app.router.routes if getattr(r, 'path', None) != '/']
    @app.get('/{path:path}')
    def spa(path: str):
        candidate = (dist / path).resolve()
        if not candidate.is_relative_to(dist.resolve()):
            return JSONResponse({'error': 'invalid path'}, status_code=404)
        return FileResponse(candidate if candidate.is_file() else dist / 'index.html')

    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_config=None, access_log=False))
    report = {'kind': 'OFFLINE actual Vue + actual API driver integration', 'runId': run_dir.name,
              'realRequests': 0, 'sourceUserDataAccess': False, 'credentialsUsed': False,
              'p17EStatus': 'NOT_COMPLETED', 'realModelPathValidated': False,
              'frontendIndexSha256': hashlib.sha256((dist / 'index.html').read_bytes()).hexdigest(),
              'checks': [], 'failures': [], 'passed': False}
    driver, client, thread = None, qa.Client(f'http://127.0.0.1:{port}', token), None
    def check(condition, name):
        if not condition:
            raise AssertionError(name)
        report['checks'].append(name)
    try:
        with loopback_only(), patch.object(teaching, 'stream_chat', no_model), \
                patch.object(llm_client, '_stream_chat', no_model), \
                patch.object(classroom_service, 'decrypt_model_key', lambda *_: 'offline-no-secret'):
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()
            deadline = time.monotonic() + 15
            while not server.started and time.monotonic() < deadline:
                time.sleep(0.05)
            check(server.started, 'isolated server started')
            item = qa.seed_subject(client, {'key': 'offline', 'title': 'OFFLINE browser contract fixture',
                'point': 'Offline even-value task', 'content': 'Authored offline task. Not a real model teaching run.'})
            sid = item['sessionId']
            def seed_authored_task():
                # Explicit offline fixture reset, not a driver retry or model response.
                with SessionLocal() as db:
                    machine = TeachingStateMachine(db)
                    progress = machine.ensure(sid)
                    progress.current_stage = 'INTERACT'
                    progress.stage_status = 'PENDING'
                    progress.current_question = ''
                    progress.question_message_id = None
                    progress.error_message = ''
                    db.commit()
                    operation = machine.begin(sid, TeachingAction(requestId=str(uuid4()), expectedRevision=progress.revision,
                        action='START', content=''), 'offline-authored-not-ai')
                    task = TeachingTask.model_validate(authored_task())
                    machine.finish(operation.id, task.instruction, task)
                    fixture = db.scalar(select(TeachingActivityInstance).where(TeachingActivityInstance.operation_id == operation.id))
                    definition = json.loads(fixture.definition_json)
                    definition['meta']['generatedBy'] = 'offline-authored-fixture-NOT-model'
                    fixture.definition_json = json.dumps(definition)
                    db.commit()
            seed_authored_task()
            driver = BrowserDriver(client, token, run_dir, qa.Redactor(), None)
            driver.start()
            driver.open_subject(item)
            driver.check_supported()
            check('OFFLINE' in driver.page.locator('.composer-box .activity-renderer').inner_text(), 'actual Vue renders authored offline task')
            state = client.state(sid)
            check('correctOptionIds' not in state['currentActivity']['definition']['interaction']['payload'], 'public API hides gold references')
            partial = {'text': '[A]', 'values': ['A'], 'inputKind': 'CHOICE'}
            events = driver.act(item, state, 'ANSWER', partial, 1)
            check(any(e['event'] == 'done' for e in events), 'partial answer actual done SSE retained')
            check(any(e['event'] == 'error' for e in events), 'partial answer automatic recheck blocked with actual error SSE')
            evaluated = client.get(f'/api/v1/classroom/sessions/{sid}/teaching/events')['evaluations'][-1]
            check(evaluated['answer'] == '[A]' and evaluated['result']['evaluation'] == 'PARTIAL', 'Vue checkbox submits actual answer, real deterministic partial evaluation SSE')
            driver.capture(item, 'partial-feedback')
            driver.restore(item)
            check(client.state(sid)['lastActivity']['studentInput'] == '[A]', 'partial answer persists after real reload')
            seed_authored_task()
            driver.open_subject(item)
            complete = {'text': '[A]、[B]', 'values': ['A', 'B'], 'inputKind': 'CHOICE'}
            events = driver.act(item, client.state(sid), 'ANSWER', complete, 2)
            check(any(e['event'] == 'done' and e['data'].get('status') == 'completed' for e in events), 'correct answer has actual completed SSE')
            check(any(e['event'] == 'error' for e in events), 'automatic START error SSE retained, not hidden as success')
            try:
                qa.require_done(events)
            except qa.QAError:
                check(True, 'combined done/error stream correctly fails acceptance')
            else:
                raise AssertionError('error SSE incorrectly accepted')
            state = client.state(sid)
            check(state['lastActivity']['studentInput'] == '[A]、[B]', 'completed activity retained in actual database')
            check(state['lastActivity']['result']['evaluatedBy'] == 'server', 'actual deterministic evaluator, not fabricated model judgment')
            driver.capture(item, 'complete-and-blocked-start')
            driver.restore_and_archive(item)
            check(bool(driver.report['restores']) and len(driver.report['screenshots']) >= 5
                  and len(set(driver.report['screenshots'])) == len(driver.report['screenshots']),
                  'actual screenshot/reload/archive operations; no overwritten screenshots')
            check(not driver.report['pageErrors'], 'no Vue page errors')
            check(counters['blockedGenerationAttempts'] == 2, 'both automatic generations blocked before network; no retries')
            # Browser security negative test: route is blocked without contacting the host.
            driver.page.evaluate("fetch('https://offline-forbidden.invalid/test').catch(() => null)")
            check(driver.report['blockedExternalRequests'] == 1, 'browser blocks off-origin request before network')
            report['passed'] = True
    except Exception as exc:
        report['failures'].append(str(exc) if isinstance(exc, (qa.QAError, AssertionError)) else type(exc).__name__)
        report['offlineFailureDetail'] = qa.Redactor([token]).text(traceback.format_exc())
        if driver and driver.page:
            try:
                driver.capture(item, 'offline-failure')
            except Exception:
                pass
    finally:
        if driver:
            driver.close()
            report['browser'] = driver.report
        server.should_exit = True
        if thread:
            thread.join(timeout=10)
        client.http.close()
        report.update(counters)
        qa.write_json(run_dir / 'evidence/offline-browser.json', report)
        qa.write_json(qa.HERE / 'p17-browser-offline.json', report)
        print(json.dumps({k: report[k] for k in ('passed', 'checks', 'failures', 'realRequests', 'runId', 'p17EStatus')}, ensure_ascii=False, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    raise SystemExit(run())
