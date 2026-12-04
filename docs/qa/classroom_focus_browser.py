"""Classroom layout regression: real Vue/API/SQLite with isolated data and mock SSE.
Run: apps/api/.venv/Scripts/python.exe docs/qa/classroom_focus_browser.py [--built]
No paid API calls or writes to the user's database. Artifacts are in a new temp directory.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler
from threading import Thread

from pdf_classroom_browser import ROOT, TEMP, free_port, ready, seed
from classroom_http_browser import LocalGateway


class FocusGateway(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        slow = "慢速验收" in payload["messages"][-1]["content"]
        text = "## 函数的极限：先理解靠近（离线验收）\n\n本讲解由回环地址模拟模型提供，不是真实模型质量验收。\n\n"
        for number in range(1, 25):
            text += f"### 阅读段落 {number:02d}\n\n"
            text += "当我们说函数趋近某个值，关注的是输入逐渐靠近目标时，输出如何变化。先观察一个完整例子，再自己尝试解释它。" * 3 + "\n\n"
        text += "讲解已完成。"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        try:
            for offset in range(0, len(text), 90):
                chunk = {"choices": [{"delta": {"content": text[offset:offset + 90]}}]}
                self.wfile.write(("data: " + json.dumps(chunk, ensure_ascii=False) + "\n\n").encode())
                self.wfile.flush()
                time.sleep(0.16 if slow else 0.008)
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass


def main():
    from playwright.sync_api import sync_playwright, expect

    course, _, body, _ = seed()
    gateway = LocalGateway(("127.0.0.1", 0), FocusGateway)
    Thread(target=gateway.serve_forever, daemon=True).start()
    api_port, web_port = free_port(), free_port()
    origin = f"http://127.0.0.1:{web_port}"
    env = dict(os.environ, MASTERY_LAB_PROXY_PORT=str(api_port))
    web = ROOT / "apps/web"
    vite = [shutil.which("node"), str(web / "node_modules/vite/bin/vite.js")]
    if "--built" in sys.argv:
        vite.append("preview")
    commands = [([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(api_port)], ROOT / "apps/api"),
                (vite + ["--host", "127.0.0.1", "--port", str(web_port)], web)]
    processes, logs, checks, errors, actions = [], [], [], [], []
    browser = None
    try:
        for index, (command, cwd) in enumerate(commands):
            log = (TEMP / f"focus-service-{index}.log").open("wb")
            logs.append(log)
            processes.append(subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=log,
                                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0))
        ready(f"http://127.0.0.1:{api_port}/api/v1/health", processes[0])
        ready(origin, processes[1])
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, channel="chrome")
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/") else route.abort())
            login = context.request.post(origin + "/api/v1/auth/login", data={
                "email": "pdf-browser@example.test", "password": "Pdf-browser-fixture-2026!"})
            assert login.ok, login.text()
            csrf = login.json()["data"]["csrfToken"]
            created = context.request.post(origin + "/api/v1/models", headers={"X-CSRF-Token": csrf}, data={
                "name": "Focus regression mock", "baseUrl": f"http://127.0.0.1:{gateway.server_port}/v1",
                "apiKey": "isolated-test-not-a-real-key", "modelName": "focus-regression-mock", "isDefault": True})
            assert created.ok, created.text()
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda request: actions.append(request.post_data_json) if request.method == "POST" and request.url.endswith(("/teaching/actions", "/teaching/control")) else None)
            page.goto(f"{origin}/courses/{course}/classroom?point={body}", wait_until="networkidle")
            expect(page.locator(".turn.assistant .turn-body").first).to_contain_text("讲解已完成。", timeout=30000)
            expect(page.get_by_role("button", name="继续下一步", exact=True)).to_be_enabled()
            before_actions = len(actions)
            conversation = page.locator(".conversation")
            composer = page.locator(".composer")
            textarea = page.locator(".composer textarea")
            initial = conversation.bounding_box()
            page.get_by_role("button", name="收起课程目录", exact=True).click()
            expect(page.locator(".catalog")).not_to_be_visible()
            expect(page.get_by_role("button", name="展开课程目录", exact=True)).to_be_focused()
            expect(page.get_by_role("button", name="展开课程目录", exact=True)).to_have_attribute("aria-expanded", "false")
            assert conversation.bounding_box()["width"] > initial["width"] + 200
            page.get_by_role("button", name="展开课程目录", exact=True).click()
            expect(page.locator(".catalog")).to_be_visible()
            checks.append("Desktop catalog collapses without an empty grid column and can reopen")

            textarea.fill("这个草稿必须保留：靠近不等于取到。")
            page.evaluate("window.__draftNode = document.querySelector('.composer textarea')")
            page.get_by_role("button", name="收起输入区", exact=True).click()
            expect(composer).not_to_be_visible()
            expect(page.get_by_text("有未发送草稿", exact=True)).to_be_visible()
            assert conversation.bounding_box()["height"] > initial["height"] + 80
            page.get_by_role("button", name="向老师提问", exact=True).click()
            expect(textarea).to_be_focused()
            expect(textarea).to_have_value("这个草稿必须保留：靠近不等于取到。")
            assert page.evaluate("window.__draftNode === document.querySelector('.composer textarea')")
            checks.append("Composer collapses, preserves its DOM/draft, and restores keyboard focus")

            page.get_by_role("button", name="展开原页", exact=True).click()
            expect(page.locator(".lesson-source img")).to_be_visible()
            page.get_by_role("button", name="下一页", exact=True).click()
            expect(page.locator(".lesson-source img")).to_have_attribute("alt", "PDF 第 3 页原图")
            page.evaluate("window.__sourceNode = document.querySelector('.lesson-source img')")
            anchor = page.get_by_role("heading", name="阅读段落 12", exact=True).first
            anchor.evaluate("el => { const box = document.querySelector('.conversation'); box.scrollTo({top: box.scrollTop + el.getBoundingClientRect().top - box.getBoundingClientRect().top - 28, behavior: 'instant'}); }")
            page.wait_for_timeout(150)
            page.screenshot(path=str(TEMP / "focus-before.png"))
            page.get_by_role("button", name="专注讲课", exact=True).click()
            expect(page.locator(".classroom")).to_have_class(re.compile("is-focused"))
            for selector in [".catalog", ".info", ".lesson-source", ".composer", ".teaching-stages"]:
                expect(page.locator(selector)).not_to_be_visible()
            focused = conversation.bounding_box()
            assert focused["width"] == 1440 and focused["height"] > 800, focused
            assert page.locator(".conversation-inner").bounding_box()["width"] <= 960
            assert abs(anchor.bounding_box()["y"] - focused["y"] - 28) < 10
            expect(page.get_by_role("button", name="继续下一步", exact=True)).to_be_enabled()
            page.screenshot(path=str(TEMP / "focus-1440-light.png"))
            anchor = page.get_by_role("heading", name="阅读段落 17", exact=True).first
            anchor.evaluate("el => { const box = document.querySelector('.conversation'); box.scrollTo({top: box.scrollTop + el.getBoundingClientRect().top - box.getBoundingClientRect().top - 28, behavior: 'instant'}); }")
            checks.append("Focus uses the viewport, hides distractions, retains reading anchor and readable line width")

            page.get_by_role("button", name="向老师提问", exact=True).click()
            expect(textarea).to_be_focused()
            expect(textarea).to_have_value("这个草稿必须保留：靠近不等于取到。")
            page.get_by_role("button", name="收起输入区", exact=True).click()
            page.keyboard.press("Control+Shift+h")
            expect(page.get_by_test_id("privacy-shield")).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.get_by_test_id("privacy-shield")).not_to_be_visible()
            expect(page.get_by_role("button", name="退出专注", exact=True)).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.get_by_role("button", name="专注讲课", exact=True)).to_be_focused()
            for selector in [".catalog", ".info", ".lesson-source", ".composer", ".teaching-stages"]:
                expect(page.locator(selector)).to_be_visible()
            expect(page.locator(".lesson-source img")).to_have_attribute("alt", "PDF 第 3 页原图")
            assert page.evaluate("window.__sourceNode === document.querySelector('.lesson-source img')")
            expect(textarea).to_have_value("这个草稿必须保留：靠近不等于取到。")
            assert abs(anchor.bounding_box()["y"] - conversation.bounding_box()["y"] - 28) < 10
            assert len(actions) == before_actions, actions
            checks.append("Esc respects privacy first; exit restores panels, PDF page and draft without model calls")

            # With a source page on narrow screens, the workspace (not the prose) scrolls.
            page.get_by_role("button", name="收起课程目录", exact=True).click()
            page.get_by_role("button", name="收起学习信息", exact=True).click()
            page.set_viewport_size({"width": 820, "height": 900})
            workspace = page.locator(".teaching-workspace")
            anchor = page.get_by_role("heading", name="阅读段落 12", exact=True).first
            anchor.evaluate("el => { const box = document.querySelector('.teaching-workspace'); box.scrollTo({top: box.scrollTop + el.getBoundingClientRect().top - box.getBoundingClientRect().top - 28, behavior: 'instant'}); }")
            page.wait_for_timeout(150)
            assert abs(anchor.bounding_box()["y"] - workspace.bounding_box()["y"] - 28) < 10
            page.get_by_role("button", name="专注讲课", exact=True).click()
            assert abs(anchor.bounding_box()["y"] - conversation.bounding_box()["y"] - 28) < 10, {
                "anchor": anchor.bounding_box(), "conversation": conversation.bounding_box(),
                "workspaceScroll": workspace.evaluate("el => el.scrollTop")}
            anchor = page.get_by_role("heading", name="阅读段落 17", exact=True).first
            anchor.evaluate("el => { const box = document.querySelector('.conversation'); box.scrollTo({top: box.scrollTop + el.getBoundingClientRect().top - box.getBoundingClientRect().top - 28, behavior: 'instant'}); }")
            page.get_by_role("button", name="退出专注", exact=True).click()
            assert abs(anchor.bounding_box()["y"] - workspace.bounding_box()["y"] - 28) < 10
            expect(page.locator(".lesson-source img")).to_have_attribute("alt", "PDF 第 3 页原图")
            page.set_viewport_size({"width": 1440, "height": 900})
            page.get_by_role("button", name="展开课程目录", exact=True).click()
            page.get_by_role("button", name="展开学习信息", exact=True).click()
            checks.append("Narrow PDF layout preserves the latest reading anchor across different scroll containers")

            page.get_by_role("button", name="暂停学习", exact=True).click()
            page.get_by_role("button", name="专注讲课", exact=True).click()
            expect(page.get_by_role("button", name="继续下一步", exact=True)).not_to_be_visible()
            page.get_by_role("button", name="继续学习", exact=True).click()
            expect(page.get_by_role("button", name="继续下一步", exact=True)).to_be_enabled()
            assert [item["action"] for item in actions[-2:]] == ["PAUSE", "RESUME"], actions
            page.get_by_role("button", name="退出专注", exact=True).click()
            checks.append("Paused focus only offers the allowed resume action, without bypassing teaching gates")

            page.get_by_role("button", name="收起课程目录", exact=True).click()
            page.get_by_role("button", name="收起学习信息", exact=True).click()
            page.get_by_role("button", name="收起原页", exact=True).click()
            page.get_by_role("button", name="收起输入区", exact=True).click()
            page.get_by_role("button", name="专注讲课", exact=True).click()
            page.get_by_role("button", name="向老师提问", exact=True).click()
            page.get_by_role("button", name="退出专注", exact=True).click()
            for selector in [".catalog", ".info", ".lesson-source", ".composer"]:
                expect(page.locator(selector)).not_to_be_visible()
            checks.append("Previously collapsed panels stay collapsed after temporary focus input")

            page.get_by_role("button", name="专注讲课", exact=True).click()
            page.get_by_role("button", name="继续下一步", exact=True).click()
            expect(page.locator(".turn.assistant")).to_have_count(2)
            expect(page.locator(".turn.assistant .turn-body").last).to_contain_text("讲解已完成。", timeout=30000)
            assert actions[-1]["action"] == "CONTINUE", actions
            page.get_by_role("button", name="向老师提问", exact=True).click()
            textarea.fill("慢速验收：请再说明一下靠近")
            page.get_by_role("button", name="发送", exact=True).click()
            expect(page.get_by_role("button", name="停止生成", exact=True)).to_be_visible()
            page.get_by_role("button", name="收起输入区", exact=True).click()
            expect(page.get_by_role("button", name="停止生成", exact=True)).to_be_visible()
            expect(page.locator(".turn.assistant .turn-body").last).to_contain_text("阅读段落 03", timeout=15000)
            page.get_by_role("button", name="退出专注", exact=True).click()
            expect(page.get_by_role("button", name="停止生成", exact=True)).to_be_visible()
            expect(page.locator(".turn.assistant .turn-body").last).to_contain_text("阅读段落 06", timeout=15000)
            page.set_viewport_size({"width": 820, "height": 900})
            page.get_by_role("button", name="展开原页", exact=True).click()
            source = page.locator(".lesson-source")
            expect(source.locator("img")).to_be_visible()
            source.evaluate("el => { const box = document.querySelector('.teaching-workspace'); box.scrollTo({top: box.scrollTop + el.getBoundingClientRect().top - box.getBoundingClientRect().top - 28, behavior: 'instant'}); }")
            body_length = page.locator(".turn.assistant .turn-body").last.evaluate("el => el.textContent.length")
            page.wait_for_function("length => [...document.querySelectorAll('.turn.assistant .turn-body')].at(-1).textContent.length > length + 150", arg=body_length)
            page.wait_for_timeout(100)
            viewport = workspace.bounding_box()
            assert source.bounding_box()["y"] < viewport["y"] + viewport["height"] / 2, {
                "source": source.bounding_box(), "workspace": viewport}
            checks.append("Streaming does not pull a narrow-screen PDF reader back to the lecture bottom")
            page.get_by_role("button", name="停止生成", exact=True).click()
            expect(page.get_by_role("button", name="停止生成", exact=True)).not_to_be_visible(timeout=15000)
            expect(page.locator(".turn-flag").last).to_have_text("已停止")
            assert actions[-1]["action"] == "ASK", actions
            checks.append("Continue and ask use real teaching API; layout changes preserve active SSE; stop stays reachable")

            page.get_by_role("button", name="收起原页", exact=True).click()
            page.set_viewport_size({"width": 1920, "height": 1080})
            page.evaluate("document.documentElement.dataset.theme = 'dark'; document.documentElement.classList.add('dark')")
            page.get_by_role("button", name="专注讲课", exact=True).click()
            page.locator(".conversation").evaluate("el => el.scrollTo({top: 0, behavior: 'instant'})")
            page.screenshot(path=str(TEMP / "focus-1920-dark.png"))
            assert conversation.bounding_box()["width"] == 1920
            assert page.locator(".conversation-inner").bounding_box()["width"] <= 960
            page.get_by_role("button", name="退出专注", exact=True).click()
            page.set_viewport_size({"width": 820, "height": 900})
            page.reload(wait_until="networkidle")
            expect(page.locator(".catalog")).not_to_be_visible()
            page.get_by_role("button", name="展开课程目录", exact=True).click()
            expect(page.locator(".catalog")).to_be_visible()
            page.get_by_role("button", name="收起课程目录", exact=True).click()
            page.get_by_role("button", name="专注讲课", exact=True).click()
            assert conversation.bounding_box()["width"] == 820
            page.get_by_role("button", name="向老师提问", exact=True).click()
            expect(textarea).to_be_visible()
            page.get_by_role("button", name="收起输入区", exact=True).click()
            page.screenshot(path=str(TEMP / "focus-820.png"))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=str(TEMP / "focus-390.png"))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            expect(page.get_by_role("button", name="退出专注", exact=True)).to_be_in_viewport()
            page.keyboard.press("Escape")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            checks.append("1920 dark, 820 and 390 layouts have no horizontal overflow and retain exit controls")

            # Browser-only teaching fixture: assert visibility does not remount the real ActivityRenderer.
            def waiting_activity(route):
                response = route.fetch()
                result = response.json()
                result["data"].update({
                    "currentStage": "CHECK", "stageStatus": "WAITING_USER", "currentQuestion": "用自己的话解释靠近。",
                    "allowedActions": ["ANSWER", "ASK", "PAUSE"], "errorMessage": "",
                    "currentActivity": {
                        "id": 98765, "activityType": "SHORT_ANSWER", "stage": "CHECK", "status": "WAITING_USER",
                        "attemptNo": 0, "hintCount": 0, "studentInput": "", "result": None, "aiFeedback": "",
                        "definition": {"type": "SHORT_ANSWER", "content": [],
                            "interaction": {"inputKind": "SHORT_TEXT", "prompt": "用自己的话解释靠近。", "payload": {}},
                            "evaluation": {"mode": "RUBRIC_AI"}},
                    },
                })
                route.fulfill(response=response, json=result)
            page.route("**/teaching", waiting_activity)
            page.set_viewport_size({"width": 1440, "height": 900})
            page.reload(wait_until="networkidle")
            page.locator(".input-mode .el-radio-button").first.click()
            answer = page.locator(".activity-renderer textarea")
            answer.fill("靠近描述的是变化趋势，而不要求取到这个值。")
            page.evaluate("window.__answerNode = document.querySelector('.activity-renderer textarea')")
            page.get_by_role("button", name="专注讲课", exact=True).click()
            expect(page.get_by_role("region", name="教学快捷操作").get_by_text("等待你的回答", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="继续下一步", exact=True)).not_to_be_visible()
            page.get_by_role("button", name="回答老师的问题", exact=True).click()
            expect(answer).to_be_focused()
            expect(answer).to_have_value("靠近描述的是变化趋势，而不要求取到这个值。")
            assert page.evaluate("window.__answerNode === document.querySelector('.activity-renderer textarea')")
            page.get_by_role("button", name="收起输入区", exact=True).click()
            page.keyboard.press("Escape")
            expect(answer).to_have_value("靠近描述的是变化趋势，而不要求取到这个值。")
            checks.append("Waiting-user fixture retains answer affordance, gated actions and mounted activity input across focus")
            assert not errors, errors
            browser.close()
        result = {"checks": checks, "pageErrors": errors, "teachingActions": [item["action"] for item in actions], "realModelCalls": 0, "artifacts": str(TEMP)}
        (TEMP / "focus-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
                else:
                    process.terminate(); process.wait(timeout=10)
        gateway.shutdown(); gateway.server_close()
        for log in logs:
            log.close()
        print(f"Isolated artifacts: {TEMP}")


if __name__ == "__main__":
    main()
