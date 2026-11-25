"""Actual Vue/Playwright driver for P1.7 isolated QA; never supplies model output.

Import is inert. start() requires a marked isolated run and matching loopback QA
status. Only same-origin requests are allowed, and the control token is added
only to those requests. No HAR/trace or browser profile is exported. Screenshots
are actual page pixels, with private model labels masked (documented in report).
Offline tests: python docs/qa/fixtures/p17-browser-test.py
Offline Vue integration: python docs/qa/fixtures/p17-browser-offline.py
Real-model path remains UNRUN; P1.7-E is NOT_COMPLETED.
"""
from __future__ import annotations

import ipaddress
from pathlib import Path
import re
import time
from urllib.parse import urlsplit

from p17_real_teaching import (QAError, browser_path, checked_run_dir, parse_sse,
                              require_done, require_supported, write_json)


def response_events(response):
    """Parse the actual completed HTTP response, never fabricate a done event."""
    if response.status != 200:
        raise QAError(f'Browser teaching request failed: HTTP {response.status}.')
    if 'text/event-stream' not in response.headers.get('content-type', ''):
        raise QAError('Browser teaching response is not SSE.')
    return parse_sse(response.text())


class BrowserDriver:
    def __init__(self, client, token, run_dir, redact, browser_executable=None):
        url = urlsplit(client.base)
        try:
            local = ipaddress.ip_address(url.hostname or '').is_loopback
        except ValueError:
            local = url.hostname == 'localhost'
        if not local or url.scheme != 'http' or url.username or url.password or url.path not in ('', '/'):
            raise QAError('Browser requires a loopback isolated HTTP server, not a remote/provider URL.')
        self.run_dir = checked_run_dir(run_dir)
        if not token:
            raise QAError('Browser requires the private QA control token.')
        self.client, self.token, self.redact = client, token, redact
        self.base = client.base.rstrip('/')
        self.origin = (url.scheme, url.hostname, url.port)
        self.executable = browser_executable
        self.pw = self.browser = self.context = self.page = None
        self._inflight, self._finished = set(), []
        self._requests = {}
        self._restore_mode = False
        self.report = {'kind': 'actual-vue-browser', 'pageErrors': [], 'screenshots': [],
                       'streams': [], 'restores': [], 'blockedExternalRequests': 0,
                       'blockedRestoreActions': 0, 'failures': [],
                       'screenshotMasks': 'private model labels/known credential strings only',
                       'realModelPathValidated': False, 'p17EStatus': 'NOT_COMPLETED'}

    def start(self):
        if self.page:
            raise QAError('Browser driver already started.')
        status = self.client.get('/qa/p17/status')
        if status.get('runId') != self.run_dir.name or status.get('pipelineVersion') != 2:
            raise QAError('Browser server identity/pipeline mismatch; no page opened.')
        from playwright.sync_api import sync_playwright
        try:
            self.pw = sync_playwright().start()
            executable = browser_path(self.executable)
            if not executable:
                candidate = Path(self.pw.chromium.executable_path)
                executable = candidate if candidate.is_file() else None
            if not executable:
                raise QAError('No installed Chromium executable; no automatic download.')
            self.browser = self.pw.chromium.launch(headless=True, executable_path=str(executable), args=[
                '--disable-background-networking', '--disable-component-update', '--disable-sync',
                '--no-first-run', '--no-proxy-server',
                '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE [::1]',
            ])
            self.context = self.browser.new_context(viewport={'width': 1440, 'height': 1000},
                                                    service_workers='block', accept_downloads=False)
            self.context.set_default_timeout(15_000)
            self.context.set_default_navigation_timeout(30_000)
            self.context.route('**/*', self._route)
            if hasattr(self.context, 'route_web_socket'):
                self.context.route_web_socket('**/*', lambda ws: ws.close())
            self.page = self.context.new_page()
            self.page.on('pageerror', lambda exc: self.report['pageErrors'].append(self.redact.text(str(exc))))
            self.page.on('request', self._requested)
            self.page.on('requestfinished', self._request_finished)
            self.page.on('requestfailed', self._request_failed)
        except BaseException:
            self.close()
            raise
        return self

    def _route(self, route):
        request = route.request
        url = urlsplit(request.url)
        if (url.scheme, url.hostname, url.port) != self.origin:
            self.report['blockedExternalRequests'] += 1
            route.abort('blockedbyclient')
            return
        path = url.path
        if self._restore_mode and path.endswith('/teaching/actions'):
            self.report['blockedRestoreActions'] += 1
            route.abort('blockedbyclient')
            return
        if request.method != 'GET' and (path.startswith('/api/v1/models') or
                re.search(r'/sessions/\d+/(start|messages|regenerate)$', path)):
            route.abort('blockedbyclient')
            return
        route.continue_(headers={**request.headers, 'X-P17-Token': self.token})

    @staticmethod
    def _is_action(request):
        return request.method == 'POST' and bool(re.search(r'/sessions/\d+/teaching/actions$', urlsplit(request.url).path))

    def _requested(self, request):
        if self._is_action(request):
            self._inflight.add(request)
            self._requests[request] = request.post_data_json

    def _request_finished(self, request):
        if request in self._inflight:
            self._inflight.discard(request)
            self._finished.append(request)

    def _request_failed(self, request):
        if request in self._inflight:
            self._inflight.discard(request)
            self._requests.pop(request, None)
            if not self._restore_mode:
                self.report['failures'].append('Teaching browser request failed; not retried.')

    def _idle(self, sid, timeout=300):
        deadline, stable = time.monotonic() + timeout, None
        while time.monotonic() < deadline:
            # Pump Playwright events; handle the real UI's automatic START as well.
            self.page.wait_for_timeout(100)
            state = self.client.state(sid)
            busy_ui = self.page.get_by_role('button', name='停止生成', exact=True).count()
            if not self._inflight and state.get('stageStatus') != 'ACTIVE' and not busy_ui:
                stable = stable or time.monotonic()
                if time.monotonic() - stable >= 0.6:
                    return state
            else:
                stable = None
        raise QAError('Browser teaching did not become idle within its finite timeout.')

    def _drain(self, item, phase):
        events = []
        pending, self._finished = self._finished, []
        for request in pending:
            record = {'subject': item['subject'], 'phase': phase, 'request': self._requests.pop(request, {})}
            try:
                response = request.response()
                if response is None:
                    raise QAError('Browser completed request has no HTTP response.')
                record['events'] = response_events(response)
                events.extend(record['events'])
            except Exception as exc:
                record['failure'] = str(exc) if isinstance(exc, QAError) else type(exc).__name__
                raise
            finally:
                self.report['streams'].append(self.redact.clean(record))
                write_json(self.run_dir / 'evidence/browser.json', self.report, self.redact)
        return events

    def open_subject(self, item):
        self.page.goto(f"{self.base}/courses/{item['courseId']}/classroom?point={item['pointId']}")
        self.page.locator('.teaching-panel').wait_for(state='visible')
        self._idle(item['sessionId'])
        events = self._drain(item, 'open-auto-start')
        if events:
            item.setdefault('browserInitialSseEvents', []).extend(events)
            require_done(events)
        self.capture(item, 'opened')

    def _activity(self):
        # Do not accidentally submit the read-only lastActivity renderer.
        renderer = self.page.locator('.composer-box .activity-renderer')
        if renderer.count() != 1:
            raise QAError('Expected one current Vue activity renderer; no legacy textarea fallback.')
        return renderer

    def check_supported(self):
        renderer = self._activity()
        if renderer.locator('.activity-unsupported').count():
            raise QAError('Vue marks the activity unsupported; no bypass or synthetic answer.')
        return renderer

    def _fill(self, definition, answer):
        require_supported(definition)
        renderer = self.check_supported()
        kind = definition['interaction']['inputKind']
        payload = definition['interaction'].get('payload', {})
        values = [str(v) for v in answer.get('values', [answer['text']])]
        if kind == 'CHOICE':
            multiple = bool(payload.get('multiple'))
            options = payload['options']
            choices = renderer.locator('.el-checkbox' if multiple else '.el-radio')
            if any(v not in {str(o['id']) for o in options} for v in values):
                raise QAError('Answer refers to a nonexistent choice.')
            for index, option in enumerate(options):
                target = choices.nth(index)
                selected = target.locator('input').is_checked()
                wanted = str(option['id']) in values
                if multiple and selected != wanted or not multiple and wanted and not selected:
                    target.click()
        elif kind in ('BLANKS', 'CALCULATION'):
            fields = renderer.locator('.blank-row input' if kind == 'BLANKS' else '.calc-row input')
            if fields.count() != len(values):
                raise QAError('Answer field count does not match actual task.')
            for index, value in enumerate(values):
                fields.nth(index).fill(value)
        elif kind in ('ORDER', 'HOTSPOT_ORDER'):
            entries = payload.get('items' if kind == 'ORDER' else 'hotspots', [])
            labels = {str(e['id']): str(e.get('label', e.get('text', e['id']))) for e in entries}
            if len(values) != len(entries) or set(values) != set(labels) or len(set(labels.values())) != len(labels):
                raise QAError('Ordering IDs/labels are ambiguous or incomplete.')
            rows = renderer.locator('.order-row')
            for target, value in enumerate(values):
                current = rows.locator('.order-label').all_text_contents()
                index = [v.strip() for v in current].index(labels[value].strip())
                for _ in range(index - target):
                    rows.nth(index).get_by_role('button', name='上移', exact=True).click()
                    index -= 1
        elif kind == 'STEPS':
            parts = [re.sub(r'^\s*\d+[.、)]\s*', '', s).strip() for s in answer['text'].splitlines() if s.strip()]
            fields = renderer.locator('.step-row input')
            fixed = payload.get('steps', [])
            if fixed:
                # A concrete model response is retained verbatim in the first field when
                # its prose is not one line per fixed step; never invent missing work.
                parts = parts if len(parts) == fields.count() else [answer['text']] + [''] * (fields.count() - 1)
            else:
                if not 1 <= len(parts) <= 20:
                    raise QAError('Derivation must have 1..20 actual authored steps.')
                while fields.count() < len(parts):
                    renderer.get_by_role('button', name='添加推导步骤', exact=True).click()
                while fields.count() > len(parts):
                    renderer.get_by_role('button', name='移除最后一步', exact=True).click()
            for index, value in enumerate(parts):
                fields.nth(index).fill(value)
        elif kind in ('SHORT_TEXT', 'DIALOGUE', 'PREDICT_OUTPUT', 'REFLECTION'):
            renderer.locator('.short-row textarea').fill(answer['text'])
        else:
            raise QAError('No implemented honest browser interaction for this task.')

    def act(self, item, state, action, answer, index):
        if state.get('pipelineVersion') != 2 or action not in state.get('allowedActions', []):
            raise QAError('Stale/invalid v2 browser action; no retry.')
        if action == 'ANSWER':
            current = state.get('currentActivity')
            if not current or answer is None:
                raise QAError('ANSWER requires current structured activity and concrete answer.')
            self._fill(current['definition'], answer)
            button = self._activity().get_by_role('button', name='提交回答', exact=True)
        elif action in ('START', 'CONTINUE'):
            label = '开始当前步骤' if action == 'START' else '继续下一步'
            button = self.page.locator('.teaching-actions').get_by_role('button', name=label, exact=True)
        else:
            raise QAError('Driver only permits bounded START/CONTINUE/ANSWER actions.')
        button.click()
        self._idle(item['sessionId'])
        events = self._drain(item, f'{index}:{action}')
        if not events:
            raise QAError('UI action produced no actual SSE; no synthetic completion.')
        return events

    def capture(self, item, suffix):
        if not re.fullmatch(r'[a-zA-Z0-9_-]+', suffix) or not re.fullmatch(r'[a-zA-Z0-9_-]+', item['subject']):
            raise QAError('Screenshot name must be a safe identifier.')
        path = self.run_dir / 'evidence/screenshots' / f"{len(self.report['screenshots']) + 1:03d}-{item['subject']}-{suffix}.png"
        path.parent.mkdir(exist_ok=True)
        masks = [self.page.locator('.turn-model'), self.page.locator('.info-block').filter(has=self.page.locator('.el-select'))]
        for value in self.redact.values:
            if len(value) >= 4:
                masks.append(self.page.get_by_text(re.compile(re.escape(value))))
        self.page.screenshot(path=str(path), full_page=True, mask=masks, animations='disabled')
        relative = str(path.relative_to(self.run_dir)).replace('\\', '/')
        self.report['screenshots'].append(relative)
        item.setdefault('screenshots', []).append(relative)
        write_json(self.run_dir / 'evidence/browser.json', self.report, self.redact)
        return path

    def restore(self, item):
        before = self.client.state(item['sessionId'])
        self._restore_mode = True  # Reload must never auto-start another paid operation.
        try:
            self.page.reload()
            self.page.locator('.teaching-panel').wait_for(state='visible')
            after = self._idle(item['sessionId'])
            fields = ('sessionId', 'pipelineVersion', 'revision', 'currentStage', 'stageStatus',
                      'currentActivity', 'lastActivity')
            if any(before.get(k) != after.get(k) for k in fields):
                raise QAError('Reload changed persisted teaching state.')
            persisted = after.get('lastActivity')
            if persisted:
                restored = self.page.locator('.last-activity .activity-renderer')
                restored.wait_for(state='visible')
                if persisted.get('result') and not restored.locator('.activity-result').count():
                    raise QAError('Persisted activity feedback is missing after reload.')
            self.capture(item, 'restored')
            result = {'subject': item['subject'], 'sameRevisionAndActivities': True,
                      'revision': after['revision'], 'lastActivityId': persisted['id'] if persisted else None}
            self.report['restores'].append(result)
            return after
        finally:
            self._restore_mode = False

    def restore_and_archive(self, item):
        self.restore(item)
        self.page.goto(self.base + '/learning')
        self.page.get_by_role('heading', name='学习档案', exact=True, level=2).wait_for(state='visible')
        self.page.wait_for_load_state('networkidle', timeout=15_000)
        self.capture(item, 'learning-archive')

    def close(self):
        # Idempotent even when launch/navigation failed; always release Playwright.
        for name in ('context', 'browser', 'pw'):
            resource = getattr(self, name)
            if resource is not None:
                try:
                    resource.stop() if name == 'pw' else resource.close()
                except Exception as exc:
                    self.report['failures'].append('close:' + type(exc).__name__)
                setattr(self, name, None)
        self.page = None
        write_json(self.run_dir / 'evidence/browser.json', self.report, self.redact)


if __name__ == '__main__':
    from p17_real_teaching import main
    raise SystemExit(main())
