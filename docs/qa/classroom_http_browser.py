"""Classroom HTTP regression with real Vue/API/SSE and a loopback-only fake model.
Run: apps/api/.venv/Scripts/python.exe docs/qa/classroom_http_browser.py [--built]
The .test hostname resolves to loopback, but is NOT a browser secure context.
No user data, production writes, or paid model calls are used.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from uuid import UUID
from http.server import ThreadingHTTPServer
from threading import Thread

from pdf_classroom_browser import ROOT, TEMP, free_port, ready, seed
from p13_mock_gateway import Gateway

HOST = "mastery-http.test"


class LocalGateway(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # HTTP clients can reset an unused connection during fixture shutdown on Windows.
        if isinstance(sys.exc_info()[1], (ConnectionResetError, ConnectionAbortedError)):
            return
        super().handle_error(request, client_address)


def main():
    from playwright.sync_api import sync_playwright, expect

    course, cover, body, _ = seed()
    gateway = LocalGateway(("127.0.0.1", 0), Gateway)
    Thread(target=gateway.serve_forever, daemon=True).start()
    api_port, web_port = free_port(), free_port()
    origin = f"http://{HOST}:{web_port}"
    local = f"http://127.0.0.1:{web_port}"
    env = dict(os.environ, MASTERY_LAB_PROXY_PORT=str(api_port),
               __VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS=HOST)
    web = ROOT / "apps/web"
    vite = [shutil.which("node"), str(web / "node_modules/vite/bin/vite.js")]
    if "--built" in sys.argv:
        vite.append("preview")
    commands = [([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(api_port)], ROOT / "apps/api"),
                (vite + ["--host", "127.0.0.1", "--port", str(web_port)], web)]
    processes, logs, errors, actions, checks = [], [], [], [], []
    try:
        for index, (command, cwd) in enumerate(commands):
            log = (TEMP / f"http-service-{index}.log").open("wb")
            logs.append(log)
            processes.append(subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=log,
                                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0))
        ready(f"http://127.0.0.1:{api_port}/api/v1/health", processes[0])
        ready(local, processes[1])
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, channel="chrome", args=[
                f"--host-resolver-rules=MAP {HOST} 127.0.0.1", "--no-proxy-server"])
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            # All browser traffic stays on our isolated server; the API's sole model is loopback.
            context.route("**/*", lambda route: route.continue_() if route.request.url.startswith((origin + "/", local + "/")) else route.abort())
            context.add_init_script("""{
                const fill = crypto.getRandomValues.bind(crypto);
                crypto.getRandomValues = function (array) {
                    if (window.__failRandom) throw new Error('synthetic random failure');
                    return fill(array);
                };
            }""")
            login = context.request.post(local + "/api/v1/auth/login", data={
                "email": "pdf-browser@example.test", "password": "Pdf-browser-fixture-2026!"})
            assert login.status == 200, login.text()
            csrf = login.json()["data"]["csrfToken"]
            created = context.request.post(local + "/api/v1/models", headers={"X-CSRF-Token": csrf}, data={
                "name": "HTTP regression mock", "baseUrl": f"http://127.0.0.1:{gateway.server_port}/v1",
                "apiKey": "isolated-test-not-a-real-key", "modelName": "http-regression-mock", "isDefault": True})
            assert created.ok, created.text()
            # APIRequestContext does not use Chromium's host resolver; copy only the test cookie.
            cookies = context.cookies(local)
            for cookie in cookies:
                cookie["domain"] = HOST
            context.add_cookies(cookies)
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            session_ids = []
            def record_action(request):
                if request.method == "POST" and request.url.endswith(("/teaching/actions", "/teaching/control")):
                    actions.append(request.post_data_json)
                    session_ids.append(int(request.url.split("/")[-3]))
            page.on("request", record_action)

            def assert_completed(count):
                expect(page.locator(".stream-error, .turn-flag.is-error, .turn-error")).to_have_count(0)
                response = context.request.get(f"{local}/api/v1/classroom/sessions/{session_ids[-1]}")
                assert response.ok, response.text()
                saved = response.json()["data"]
                replies = [message for message in saved["messages"] if message["role"] == "assistant"]
                assert not saved["streaming"] and len(replies) == count, saved
                assert all(message["status"] == "completed" and not message["errorMessage"]
                           and message["content"].endswith("补充：实际项目会用它来组织数据。")
                           for message in replies), replies
            try:
                page.goto(f"{origin}/courses/{course}/classroom?point={body}", wait_until="networkidle")
                capabilities = page.evaluate("({secure: isSecureContext, randomUUID: typeof crypto.randomUUID, getRandomValues: typeof crypto.getRandomValues})")
                print("HTTP capabilities:", capabilities, flush=True)
                assert capabilities == {"secure": False, "randomUUID": "undefined", "getRandomValues": "function"}, capabilities
                expect(page.locator(".turn.assistant .turn-body").first).to_contain_text("模拟验收", timeout=20000)
                send = page.get_by_role("button", name="发送", exact=True)
                draft = page.locator(".composer textarea")
                expect(page.get_by_role("button", name="继续下一步", exact=True)).to_be_enabled(timeout=20000)
                assert actions[0]["action"] == "START", actions
                assert_completed(1)
                checks.append("Non-secure HTTP: configured model automatically starts and persists the first lesson")

                draft.fill("请再解释一下这个知识点")
                send.click()
                expect(page.locator(".turn.assistant")).to_have_count(2)
                expect(page.locator(".turn.assistant .turn-body").last).to_contain_text("模拟验收", timeout=20000)
                # networkidle alone may still refer to the earlier navigation while SSE is active.
                expect(page.get_by_role("button", name="停止生成", exact=True)).to_have_count(0, timeout=20000)
                expect(page.get_by_role("button", name="继续下一步", exact=True)).to_be_enabled(timeout=20000)
                page.wait_for_load_state("networkidle")
                expect(page.get_by_role("button", name="暂停学习", exact=True)).to_be_enabled()
                assert actions[-1]["action"] == "ASK", actions
                assert_completed(2)
                checks.append("HTTP: user question reaches API and receives a persisted SSE reply")

                page.get_by_role("button", name="暂停学习", exact=True).click()
                expect(page.get_by_role("button", name="继续学习", exact=True)).to_be_enabled()
                page.get_by_role("button", name="继续学习", exact=True).click()
                expect(page.get_by_role("button", name="暂停学习", exact=True)).to_be_enabled()
                assert [item["action"] for item in actions[-2:]] == ["PAUSE", "RESUME"], actions
                before = len(actions)
                page.reload(wait_until="networkidle")
                expect(page.locator(".turn.assistant")).to_have_count(2)
                assert len(actions) == before, actions
                assert_completed(2)
                checks.append("HTTP: pause/resume work; reload restores replies without duplicate generation")

                page.evaluate("window.__failRandom = true")
                page.get_by_role("button", name="暂停学习", exact=True).click()
                expect(page.locator(".stream-error")).to_contain_text("无法创建教学请求")
                page.evaluate("window.__failRandom = false")
                page.get_by_role("button", name="暂停学习", exact=True).click()
                expect(page.get_by_role("button", name="继续学习", exact=True)).to_be_enabled()
                expect(page.locator(".stream-error")).to_have_count(0)
                page.get_by_role("button", name="继续学习", exact=True).click()
                expect(page.get_by_role("button", name="暂停学习", exact=True)).to_be_enabled()
                before = len(actions)
                checks.append("Control preparation failure is visible and successful retry clears stale error")

                # A synchronous failure before fetch must not disappear into an unhandled promise.
                page.evaluate("window.__failRandom = true")
                draft.fill("请求准备失败后保留这份草稿")
                send.click()
                expect(page.locator(".stream-error")).to_contain_text("无法创建教学请求", timeout=5000)
                expect(draft).to_have_value("请求准备失败后保留这份草稿")
                assert len(actions) == before, actions
                page.evaluate("window.__failRandom = false")
                expect(send).to_be_enabled()
                send.click()
                expect(page.locator(".turn.assistant")).to_have_count(3)
                expect(page.locator(".turn.assistant .turn-body").last).to_contain_text("模拟验收", timeout=20000)
                expect(page.locator(".stream-error")).to_have_count(0)
                # networkidle alone may still refer to the earlier navigation while SSE is active.
                expect(page.get_by_role("button", name="停止生成", exact=True)).to_have_count(0, timeout=20000)
                expect(page.get_by_role("button", name="继续下一步", exact=True)).to_be_enabled(timeout=20000)
                page.wait_for_load_state("networkidle")
                assert_completed(3)
                checks.append("Synchronous request preparation failure is visible, keeps draft, and allows retry")

                page.route("**/teaching/actions", lambda route: route.fulfill(status=502, content_type="application/json", body=json.dumps({"code": 502, "message": "模拟服务暂不可用", "data": None})))
                draft.fill("网络错误后保留这份草稿")
                send.click()
                expect(page.locator(".stream-error")).to_contain_text("模拟服务暂不可用")
                expect(draft).to_have_value("网络错误后保留这份草稿")
                expect(send).to_be_enabled()
                page.unroute("**/teaching/actions")
                checks.append("HTTP 502 produces visible error, restores input, and releases busy state")

                # Fresh point: failed automatic start can be retried with the existing Start button.
                page.add_init_script("window.__failRandom = true")
                page.goto(f"{origin}/courses/{course}/classroom?point={cover}", wait_until="networkidle")
                expect(page.locator(".stream-error")).to_contain_text("无法创建教学请求")
                page.evaluate("window.__failRandom = false")
                page.get_by_role("button", name="开始当前步骤", exact=True).click()
                expect(page.locator(".turn.assistant .turn-body").first).to_contain_text("模拟验收", timeout=20000)
                # networkidle alone may still refer to the earlier navigation while SSE is active.
                expect(page.get_by_role("button", name="停止生成", exact=True)).to_have_count(0, timeout=20000)
                expect(page.get_by_role("button", name="继续下一步", exact=True)).to_be_enabled(timeout=20000)
                page.wait_for_load_state("networkidle")
                assert_completed(1)
                checks.append("Failed automatic start is visible and the manual Start button recovers")

                # Loopback is a secure context in Chrome; verify the native randomUUID path too.
                page.goto(f"{local}/courses/{course}/classroom?point={body}", wait_until="networkidle")
                assert page.evaluate("isSecureContext && typeof crypto.randomUUID === 'function'")
                draft.fill("安全上下文也能继续提问")
                send.click()
                expect(page.locator(".turn.assistant")).to_have_count(4)
                expect(page.locator(".turn.assistant .turn-body").last).to_contain_text("模拟验收", timeout=20000)
                # networkidle alone may still refer to the earlier navigation while SSE is active.
                expect(page.get_by_role("button", name="停止生成", exact=True)).to_have_count(0, timeout=20000)
                expect(page.get_by_role("button", name="继续下一步", exact=True)).to_be_enabled(timeout=20000)
                page.wait_for_load_state("networkidle")
                page.reload(wait_until="networkidle")
                expect(page.locator(".turn.assistant")).to_have_count(4)
                expect(page.locator(".turn.assistant .turn-body").last).to_contain_text("模拟验收")
                assert_completed(4)
                checks.append("Secure loopback origin: native randomUUID sends questions; completed replies survive reload")
                ids = [item["requestId"] for item in actions]
                assert all(UUID(value).version == 4 for value in ids), ids
                assert len(ids) == len(set(ids)), ids
                assert not errors, errors
                page.screenshot(path=str(TEMP / "classroom-http-success.png"), full_page=True)
            except Exception:
                page.screenshot(path=str(TEMP / "classroom-http-failed.png"), full_page=True)
                print(json.dumps({"pageErrors": errors, "actions": actions, "checks": checks}, ensure_ascii=False, indent=2), flush=True)
                raise
            finally:
                browser.close()
        print(json.dumps({"checks": checks, "pageErrors": errors, "teachingRequests": len(actions), "artifacts": str(TEMP)}, ensure_ascii=False, indent=2))
    finally:
        for process in reversed(processes):
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        for log in logs:
            log.close()
        gateway.shutdown()
        gateway.server_close()
        print("Isolated artifacts:", TEMP, flush=True)


if __name__ == "__main__":
    main()
