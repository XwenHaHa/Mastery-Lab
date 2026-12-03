"""Global privacy shield regression, isolated DB + real Vue/FastAPI + Chrome.
Run: apps/api/.venv/Scripts/python.exe docs/qa/privacy_shield_browser.py
Reuses the synthetic PDF fixture; no real account, user data, or model calls.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

from pdf_classroom_browser import ROOT, TEMP, free_port, ready, seed

NAVIGATE = "async path => { const { default: router } = await import('/src/router/index.ts'); await router.push(path); }"
SHIELD = '[data-testid="privacy-shield"]'
HOTKEY = "Control+Shift+h"


def covered(page):
    from playwright.sync_api import expect
    shield = page.locator(SHIELD)
    expect(shield).to_have_count(1)
    expect(shield).to_be_visible()
    page.wait_for_function("""() => {
      const el = document.querySelector('[data-testid="privacy-shield"]');
      const backdrop = el?.querySelector('.shield-backdrop');
      return el && !el.classList.contains('is-peeking') && getComputedStyle(el).opacity === '1'
        && (!backdrop || getComputedStyle(backdrop).opacity === '1');
    }""")
    assert shield.evaluate("el => el.parentElement === document.body"), "shield must escape route/layout stacking contexts"
    bounds = shield.bounding_box()
    size = page.viewport_size
    assert bounds == {"x": 0, "y": 0, "width": size["width"], "height": size["height"]}, bounds
    assert page.evaluate("""() => {
      const shield = document.querySelector('[data-testid="privacy-shield"]');
      return [1, innerWidth / 2, innerWidth - 1].every(x =>
        [1, innerHeight / 2, innerHeight - 1].every(y =>
          shield.contains(document.elementFromPoint(x, y))));
    }"""), "a header, modal, or image viewer is above the privacy shield"


def hidden(page):
    from playwright.sync_api import expect
    expect(page.locator(SHIELD)).to_have_count(0)



def check_peek_controls(page, origin, checks):
    from playwright.sync_api import expect
    page.goto(origin + "/settings", wait_until="networkidle")
    page.keyboard.press(HOTKEY)
    covered(page)
    switch = page.locator('.shield .el-switch')
    switch_input = page.locator(SHIELD).get_by_role('switch', name='移入临时查看', exact=True)
    switch.click()
    expect(switch_input).to_have_attribute("aria-checked", "true")
    page.mouse.move(100, 100)
    expect(page.locator(SHIELD)).to_have_class("shield is-peeking")
    page.locator(SHIELD).evaluate("async el => { await Promise.all(el.getAnimations({subtree: true}).map(a => a.finished.catch(() => {}))); }")
    # Playwright's is_visible() ignores opacity: measure the actual ancestor chain.
    opacity = switch.evaluate("""el => {
      let opacity = 1;
      for (let node = el; node; node = node.parentElement) opacity *= Number(getComputedStyle(node).opacity);
      return opacity;
    }""")
    assert opacity == 1, f"hover mode hides its own off switch (effective opacity={opacity})"

    # Background clicks must neither remove the shield nor reach underlying content.
    page.evaluate("""() => {
      window.privacyClickThroughs = 0;
      document.querySelector('#app').addEventListener('click', () => window.privacyClickThroughs++);
    }""")
    page.mouse.click(100, 100)
    expect(page.locator(SHIELD)).to_have_count(1)
    assert page.evaluate("window.privacyClickThroughs") == 0
    assert page.evaluate("JSON.parse(localStorage.getItem('mastery-lab:privacy-shield')).enabled") is True

    # Use the same switch to turn the preference off while keeping concealment enabled.
    switch.hover()
    covered(page)
    switch.click()
    covered(page)
    expect(switch_input).to_have_attribute("aria-checked", "false")
    prefs = page.evaluate("JSON.parse(localStorage.getItem('mastery-lab:privacy-shield'))")
    assert prefs["enabled"] is True and prefs["peekOnHover"] is False, prefs
    page.mouse.move(100, 100)
    page.mouse.click(100, 100)
    covered(page)
    page.reload(wait_until="networkidle")
    covered(page)
    expect(switch_input).to_have_attribute("aria-checked", "false")

    # Keyboard users can operate the switch; focused controls do not start peeking.
    switch_input.focus()
    page.keyboard.press("Space")
    expect(switch_input).to_have_attribute("aria-checked", "true")
    covered(page)
    page.keyboard.press("Space")
    expect(switch_input).to_have_attribute("aria-checked", "false")
    covered(page)

    # Touch-like pointer movement is not a hover gesture; do not schedule a reveal.
    switch.click()
    page.mouse.move(2, 2)
    page.locator(SHIELD).dispatch_event("pointermove", {"pointerType": "touch", "clientX": 100, "clientY": 100})
    page.wait_for_timeout(350)  # Deliberately exceed the 140 ms reveal delay.
    covered(page)
    switch.click()
    for size in [{"width": 1440, "height": 900}, {"width": 390, "height": 844}]:
        page.set_viewport_size(size)
        covered(page)
        expect(switch).to_be_in_viewport(ratio=1)
        expect(page.get_by_role("button", name="显示内容", exact=True)).to_be_in_viewport(ratio=1)
        page.screenshot(path=str(TEMP / f"privacy-controls-{size['width']}.png"), animations="disabled")
    page.set_viewport_size({"width": 1440, "height": 900})
    switch.click()
    # Return to the controls before the delay completes: the pending peek must be cancelled.
    page.mouse.move(100, 100)
    switch.hover()
    page.wait_for_timeout(350)
    covered(page)
    page.mouse.move(100, 100)
    expect(page.locator(SHIELD)).to_have_class("shield is-peeking")
    expect(page.locator('.shield-backdrop')).to_have_css("opacity", "0")
    page.screenshot(path=str(TEMP / "privacy-peeking-controls.png"), animations="disabled")
    switch.click()
    page.get_by_role("button", name="显示内容", exact=True).click()
    hidden(page)
    checks.append("临时查看时开关仍清晰可见；关闭只恢复遮挡；背景点击不解除/不穿透；键盘、触屏与窄屏可操作")


def check_authenticated(page, origin, course, point, checks):
    from playwright.sync_api import expect
    classroom = f"/courses/{course}/classroom?point={point}"
    page.goto(origin + classroom, wait_until="networkidle")
    expect(page.locator('.stage-title h1')).to_have_text("函数与连续（跨两页）")
    # RED before implementation: Classroom is outside AppShell, so no hotkey listener exists.
    page.keyboard.press(HOTKEY)
    covered(page)
    page.keyboard.press("Escape")
    hidden(page)
    page.get_by_role("button", name="遮住整个窗口", exact=True).click()
    covered(page)
    page.get_by_role("button", name="显示内容", exact=True).click()
    hidden(page)
    checks.append("直接进入 Classroom：全局快捷键和课堂按钮均能开关遮罩")

    page.get_by_role("button", name="展开原页", exact=True).click()
    image = page.locator('.lesson-source img')
    expect(image).to_be_visible()
    page.wait_for_function("document.querySelector('.lesson-source img')?.naturalWidth > 0")
    image.click()
    viewer = page.locator('.el-image-viewer__wrapper')
    expect(viewer).to_be_visible()
    # Even an overlay with a high explicit z-index must be covered.
    viewer.evaluate("el => el.style.zIndex = '100000'")
    page.keyboard.press(HOTKEY)
    covered(page)
    page.screenshot(path=str(TEMP / "privacy-over-pdf.png"), animations="disabled")
    page.keyboard.press("Escape")
    hidden(page)
    expect(viewer).to_be_visible()
    page.keyboard.press("Escape")
    expect(viewer).to_have_count(0)
    checks.append("PDF 放大层被完整覆盖；Esc 只恢复遮罩，不误关原图")

    page.evaluate(NAVIGATE, f"/courses/{course}")
    page.get_by_role("button", name="预览 / 调整页面").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    page.keyboard.press(HOTKEY)
    covered(page)
    page.keyboard.press("Escape")
    hidden(page)
    expect(dialog).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).not_to_be_visible()
    checks.append("页面筛选弹窗上方可打开遮罩，恢复时不破坏弹窗状态")

    page.keyboard.press(HOTKEY)
    covered(page)
    original = page.locator(SHIELD).element_handle()
    for path in ["/", "/courses", "/courses/import", "/learning", "/learning/mistakes", "/models", "/settings", "/account/password", "/admin/users", "/not-a-real-page", classroom]:
        page.evaluate(NAVIGATE, path)
        page.wait_for_load_state("networkidle")
        covered(page)
        assert original.evaluate("el => el === document.querySelector('[data-testid=privacy-shield]')"), path
    page.reload(wait_until="networkidle")
    covered(page)
    page.keyboard.press(HOTKEY)
    hidden(page)
    checks.append("11 个页面 SPA 切换保持同一遮罩，课堂刷新保持开关，快捷键不重复监听")

    page.evaluate(NAVIGATE, "/settings")
    shortcut_row = page.locator('.privacy-row').filter(has=page.locator('.privacy-label', has_text="快捷键"))
    shortcut_row.locator('.el-select').click()
    page.get_by_role("option", name="Ctrl + Shift + X", exact=True).click()
    page.evaluate(NAVIGATE, classroom)
    page.keyboard.press(HOTKEY)
    hidden(page)
    page.keyboard.press("Control+Shift+x")
    covered(page)
    page.reload(wait_until="networkidle")
    covered(page)
    page.keyboard.press("Control+Shift+x")
    hidden(page)
    checks.append("自定义快捷键在独立课堂与刷新后生效，旧快捷键不再触发")

    page.keyboard.press("Control+Shift+x")
    page.locator('.shield .el-switch').click()
    page.mouse.move(2, 2)
    covered(page)
    page.mouse.move(100, 100)
    expect(page.locator(SHIELD)).to_have_class("shield is-peeking")
    page.evaluate(NAVIGATE, "/settings")
    covered(page)
    page.mouse.move(101, 101)
    expect(page.locator(SHIELD)).to_have_class("shield is-peeking")
    page.evaluate("window.dispatchEvent(new Event('blur'))")
    covered(page)
    page.locator('.shield .el-switch').click()
    page.mouse.move(2, 2)
    for size in [{"width": 1440, "height": 900}, {"width": 1280, "height": 720}, {"width": 390, "height": 844}]:
        page.set_viewport_size(size)
        covered(page)
    page.screenshot(path=str(TEMP / "privacy-mobile.png"), animations="disabled")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.keyboard.press("Escape")
    hidden(page)
    checks.append("临时查看在路由切换/窗口失焦后重新盖住，三种窗口尺寸完整覆盖")


def main():
    from playwright.sync_api import sync_playwright, expect
    course, _, point, _ = seed()
    api_port, web_port = free_port(), free_port()
    origin = f"http://127.0.0.1:{web_port}"
    web = ROOT / "apps/web"
    env = dict(os.environ, MASTERY_LAB_PROXY_PORT=str(api_port))
    commands = [([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(api_port)], ROOT / "apps/api"),
                ([shutil.which("node"), str(web / "node_modules/vite/bin/vite.js"), "--host", "127.0.0.1", "--port", str(web_port), "--strictPort"], web)]
    processes, logs, checks, errors, model_requests = [], [], [], [], []
    try:
        for index, (command, cwd) in enumerate(commands):
            log = (TEMP / f"privacy-service-{index}.log").open("wb")
            logs.append(log)
            processes.append(subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0))
        ready(f"http://127.0.0.1:{api_port}/api/v1/health", processes[0])
        ready(origin, processes[1])
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, channel="chrome")
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin) else route.abort())
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda req: model_requests.append(req.url) if req.method == "POST" and ("source-vision" in req.url or req.url.endswith("/stream")) else None)
            login = context.request.post(origin + "/api/v1/auth/login", data={"email": "pdf-browser@example.test", "password": "Pdf-browser-fixture-2026!"})
            assert login.status == 200, login.text()
            check_peek_controls(page, origin, checks)
            check_authenticated(page, origin, course, point, checks)
            anonymous = browser.new_context(viewport={"width": 1440, "height": 900})
            login_page = anonymous.new_page()
            login_page.on("pageerror", lambda error: errors.append(str(error)))
            login_page.goto(origin + "/login", wait_until="networkidle")
            login_page.keyboard.press(HOTKEY)
            covered(login_page)
            login_page.reload(wait_until="networkidle")
            covered(login_page)
            login_page.keyboard.press("Escape")
            hidden(login_page)
            checks.append("未登录页面同样支持快捷键、整窗遮罩与刷新保持")
            touch = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
            touch_page = touch.new_page()
            touch_page.on("pageerror", lambda error: errors.append(str(error)))
            touch_page.goto(origin + "/login", wait_until="networkidle")
            touch_page.keyboard.press(HOTKEY)
            touch_switch = touch_page.locator('.shield .el-switch')
            touch_input = touch_page.locator(SHIELD).get_by_role('switch', name='移入临时查看', exact=True)
            touch_switch.tap()
            expect(touch_input).to_have_attribute('aria-checked', 'true')
            touch_page.touchscreen.tap(100, 100)
            touch_page.wait_for_timeout(350)
            covered(touch_page)
            touch_switch.tap()
            expect(touch_input).to_have_attribute('aria-checked', 'false')
            covered(touch_page)
            prefs = touch_page.evaluate("JSON.parse(localStorage.getItem('mastery-lab:privacy-shield'))")
            assert prefs["enabled"] is True and prefs["peekOnHover"] is False, prefs
            touch_page.get_by_role("button", name="显示内容", exact=True).tap()
            hidden(touch_page)
            checks.append("真实浏览器触屏模拟：开关可点开/点关，背景触摸不触发临时查看或解除，显示内容按钮可解除")
            browser.close()
        assert not errors, errors
        assert not model_requests, model_requests
        result = {"checks": checks, "pageErrors": errors, "modelRequests": model_requests, "artifacts": str(TEMP)}
        (TEMP / "privacy-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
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
        print("Isolated artifacts:", TEMP)


if __name__ == "__main__":
    main()
