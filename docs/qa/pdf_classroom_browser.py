"""Isolated PDF classroom acceptance. No real models, accounts, or user DB used.
Run: apps/api/.venv/Scripts/python.exe docs/qa/pdf_classroom_browser.py
Requires the existing Playwright test dependency and an installed Chrome/Edge.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
TEMP = Path(tempfile.mkdtemp(prefix="mastery-pdf-browser-"))
os.environ["MASTERY_LAB_DATA_DIR"] = str(TEMP / "data")
os.environ["MASTERY_LAB_DATABASE_URL"] = "sqlite:///" + (TEMP / "test.db").as_posix()
sys.path.insert(0, str(ROOT / "apps/api"))


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def seed():
    import pypdfium2 as pdfium
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    from app.db import init_db, SessionLocal
    from app.db.models import Course, Chapter, KnowledgePoint, Material
    from app.services.auth import create_initial_admin
    init_db()
    with SessionLocal() as db:
        user = create_initial_admin(db, "pdf-browser@example.test", "Pdf-browser-fixture-2026!")
        db.info["owner_id"] = user.id
        course = Course(title="PDF 原页验收教材", source_type="pdf", source_name="synthetic.pdf", status="active")
        db.add(course); db.flush()
        chapter = Chapter(course_id=course.id, title="PDF 阅读", sort_order=0)
        db.add(chapter); db.flush()
        cover = KnowledgePoint(chapter_id=chapter.id, title="封面", content="封面", sort_order=0)
        body = KnowledgePoint(chapter_id=chapter.id, title="函数与连续（跨两页）", content="定义：函数与连续。例1 求极限。", sort_order=1)
        db.add_all([cover, body]); db.flush()
        blocks = []
        for number, text in enumerate(["封面\n数学教材", "定义：函数与连续\n例1 求函数极限", "例2 连续函数\n请观察原图与公式"], 1):
            pdf_path = TEMP / f"source-{number}.pdf"
            writer = canvas.Canvas(str(pdf_path), pagesize=(500, 660))
            writer.setFont("STSong-Light", 22)
            for line_number, line in enumerate(text.splitlines()):
                writer.drawString(40, 590 - line_number * 32, line)
            writer.line(40, 450, 430, 450)
            writer.setFont("Helvetica", 20)
            writer.drawString(40, 390, f"Page {number}: f(x) = x + 1")
            writer.save()
            relative = f"materials/{course.id}/page-{number}.png"
            path = TEMP / "data" / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            document = pdfium.PdfDocument(str(pdf_path))
            pdf_page = document[0]
            bitmap = pdf_page.render(scale=1.5)
            bitmap.to_pil().save(path)
            bitmap.close(); pdf_page.close(); document.close()
            material = Material(course_id=course.id, file_name=path.name, relative_path=relative, mime_type="image/png", kind="image", size_bytes=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            db.add(material); db.flush()
            blocks.append({"id": f"p{number}", "content_type": "paragraph", "content": {"text": text, "runs": []}, "source_location": {"page_number": number, "quality": "normal"}, "material_refs": [material.id]})
        course.parse_meta = json.dumps({"source_document": {"schema_version": 1, "document_id": "synthetic-pdf", "source_name": "synthetic.pdf", "source_type": "pdf", "warnings": [], "blocks": blocks, "point_sources": {str(cover.id): ["p1"], str(body.id): ["p2", "p3"]}}})
        db.commit()
        return course.id, cover.id, body.id, blocks[1]["material_refs"][0]


def ready(url, process):
    for _ in range(120):
        if process.poll() is not None:
            raise RuntimeError(f"Service exited; logs at {TEMP}")
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"Service not ready: {url}; logs at {TEMP}")



def check_import_actions(page, context, origin, checks):
    from playwright.sync_api import expect
    page.goto(origin + "/courses/import", wait_until="networkidle")
    markdown = "# 长教程操作栏验收\n\n" + "\n\n".join(
        f"## 第 {number} 章\n\n### 学习点 {number}\n\n这是第 {number} 章的教材正文。" for number in range(1, 49)
    )
    with page.expect_response(lambda response: response.request.method == "POST" and response.url.endswith("/courses/upload")) as uploaded:
        page.locator('input[type=file]').set_input_files({"name": "long-tutorial.md", "mimeType": "text/markdown", "buffer": markdown.encode("utf-8")})
    assert uploaded.value.status == 201, uploaded.value.text()
    draft = uploaded.value.json()["data"]
    expect(page.locator('.chapter')).to_have_count(48)
    confirm = page.get_by_role("button", name="确认创建课程", exact=True)
    cancel = page.get_by_role("button", name="取消导入", exact=True)
    # This assertion must run before click(), which would otherwise auto-scroll.
    expect(confirm).to_be_in_viewport(ratio=1, timeout=2000)
    preview = page.get_by_role("region", name="课程结构预览")
    for width, height in [(1440, 900), (1280, 720), (390, 844)]:
        page.set_viewport_size({"width": width, "height": height})
        assert preview.evaluate("el => el.scrollHeight > el.clientHeight")
        for fraction in [0, 0.5, 1]:
            preview.evaluate("(el, fraction) => el.scrollTop = (el.scrollHeight - el.clientHeight) * fraction", fraction)
            expect(confirm).to_be_in_viewport(ratio=1)
            expect(cancel).to_be_in_viewport(ratio=1)
            assert preview.bounding_box()["y"] + preview.bounding_box()["height"] <= page.locator('.preview-foot').bounding_box()["y"] + 1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        expect(page.get_by_role("button", name="添加章节", exact=True)).to_be_in_viewport(ratio=1)
        preview.evaluate("el => el.scrollTop = 0")
        page.screenshot(path=str(TEMP / f"import-actions-{width}.png"), animations="disabled")
    page.set_viewport_size({"width": 1440, "height": 900})
    # Inspect the pending request without mocking its real backend response.
    pending_checks = []
    def verify_pending_confirm(route):
        expect(cancel).to_be_disabled()
        expect(page.get_by_role("button", name="重新选择文件", exact=True)).to_be_disabled()
        pending_checks.append("saving actions disabled")
        route.continue_()
    confirm_pattern = f"**/courses/{draft['id']}/confirm"
    page.route(confirm_pattern, verify_pending_confirm)
    # Confirm from the top of the preview and verify the real backend transition.
    with page.expect_response(lambda response: response.request.method == "POST" and response.url.endswith(f"/courses/{draft['id']}/confirm")) as confirmed:
        confirm.click()
    assert confirmed.value.status == 200, confirmed.value.text()
    page.wait_for_url(f"{origin}/courses/{draft['id']}")
    saved = context.request.get(f"{origin}/api/v1/courses/{draft['id']}").json()["data"]
    assert saved["status"] == "active"
    assert pending_checks == ["saving actions disabled"]
    page.unroute(confirm_pattern, verify_pending_confirm)
    checks.append("48 章长教程：首屏/中间/末尾确认与取消始终可见，3 种窗口尺寸无横向溢出；首屏确认真实创建课程，提交期间禁止取消/重选")
    return draft["id"]



def check_pdf_import_actions(page, context, origin, checks):
    from playwright.sync_api import expect
    from reportlab.pdfgen import canvas
    pdf_path = TEMP / "long-preview.pdf"
    writer = canvas.Canvas(str(pdf_path), pagesize=(500, 660))
    for number in range(1, 17):
        writer.setFont("Helvetica-Bold", 20)
        writer.drawString(40, 600, f"Chapter {number}: Functions")
        writer.setFont("Helvetica", 12)
        for line in range(12):
            writer.drawString(40, 555 - line * 30, f"Example {line + 1}: f(x) = x + {number}. Observe the result carefully.")
        writer.showPage()
    writer.save()
    page.goto(origin + "/courses/import", wait_until="networkidle")
    with page.expect_response(lambda response: response.request.method == "POST" and response.url.endswith("/courses/upload"), timeout=90000) as uploaded:
        page.locator('input[type=file]').set_input_files(str(pdf_path))
    assert uploaded.value.status == 201, uploaded.value.text()
    draft = uploaded.value.json()["data"]
    source = page.get_by_test_id("source-document-preview")
    expect(source).to_have_attribute("aria-busy", "false")
    page.wait_for_load_state("networkidle")
    confirm = page.get_by_role("button", name="确认创建课程", exact=True)
    cancel = page.get_by_role("button", name="取消导入", exact=True)
    preview = page.get_by_role("region", name="课程结构预览")
    expect(confirm).to_be_in_viewport(ratio=1)
    page.get_by_role("button", name="预览 / 调整页面").click()
    expect(page.get_by_role("dialog")).to_be_visible()
    # The confirmation bar must not sit above a teleported page-selection dialog.
    page.get_by_role("dialog").get_by_role("button", name="关闭", exact=True).click()
    expect(page.get_by_role("dialog")).not_to_be_visible()
    for fraction in [0, 0.5, 1]:
        preview.evaluate("(el, fraction) => el.scrollTop = (el.scrollHeight - el.clientHeight) * fraction", fraction)
        expect(confirm).to_be_in_viewport(ratio=1)
        expect(cancel).to_be_in_viewport(ratio=1)
    preview.evaluate("el => el.scrollTop = 0")
    page.get_by_role("button", name="切换到深色主题", exact=True).click()
    page.screenshot(path=str(TEMP / "import-pdf-actions-dark.png"), animations="disabled")
    page.get_by_role("button", name="切换到浅色主题", exact=True).click()
    with page.expect_response(lambda response: response.request.method == "DELETE" and response.url.endswith(f"/courses/{draft['id']}")) as removed:
        cancel.click()
    assert removed.value.status == 200, removed.value.text()
    page.wait_for_url(origin + "/courses")
    assert context.request.get(f"{origin}/api/v1/courses/{draft['id']}").status == 404
    checks.append("16 页真实合成 PDF：来源预览加载后操作栏仍常驻，页面筛选弹窗正常，深色主题截图与取消草稿验证通过")


def check_collapsed_classroom(page, origin, course, body, checks, other_course_id):
    from playwright.sync_api import expect
    requests = []
    def record(request):
        if "/source-document" in request.url or "/source-vision" in request.url or "/materials/" in request.url:
            requests.append(request.url)
    page.on("request", record)
    try:
        page.set_viewport_size({"width": 1440, "height": 900})
        page.goto(f"{origin}/courses/{course}/classroom?point={body}", wait_until="networkidle")
        expect(page.locator('.lesson-source')).to_have_count(0, timeout=2000)
        toggle = page.locator('.stage-actions').get_by_role("button", name="展开原页", exact=True)
        expect(toggle).to_have_attribute("aria-expanded", "false")
        assert not requests, requests
        page.screenshot(path=str(TEMP / "classroom-collapsed.png"), animations="disabled")
        await_open = page.locator('.stage-actions').get_by_role("button", name="收起原页", exact=True)
        toggle.click()
        expect(await_open).to_have_attribute("aria-expanded", "true")
        expect(page.locator('.lesson-source img')).to_be_visible()
        page.wait_for_load_state("networkidle")
        page.wait_for_function("document.querySelector('.lesson-source img')?.naturalWidth > 0")
        assert requests
        expanded_width = page.locator('.conversation').bounding_box()["width"]
        await_open.click()
        expect(page.locator('.lesson-source')).to_have_count(0)
        assert page.locator('.conversation').bounding_box()["width"] > expanded_width
        expect(toggle).to_have_attribute("aria-expanded", "false")
        requests.clear()
        page.get_by_role("button", name="上一个知识点", exact=True).click()
        page.wait_for_load_state("networkidle")
        expect(page.locator('.lesson-source')).to_have_count(0)
        assert not requests, requests
        page.get_by_role("button", name="下一个知识点", exact=True).click()
        page.wait_for_load_state("networkidle")
        expect(page.locator('.lesson-source')).to_have_count(0)
        assert not requests, requests
        toggle.click()
        expect(page.locator('.lesson-source img')).to_be_visible()
        page.get_by_role("button", name="上一个知识点", exact=True).click()
        expect(page.locator('.lesson-source img')).to_have_attribute("alt", "PDF 第 1 页原图")
        page.get_by_role("button", name="下一个知识点", exact=True).click()
        expect(page.locator('.lesson-source img')).to_have_attribute("alt", "PDF 第 2 页原图")
        page.wait_for_load_state("networkidle")
        # SPA navigation reuses ClassroomView; reload alone cannot detect stale refs.
        if other_course_id is not None:
            requests.clear()
            navigate = "async path => { const { default: router } = await import('/src/router/index.ts'); await router.push(path); }"
            page.evaluate(navigate, f"/courses/{other_course_id}/classroom")
            page.wait_for_load_state("networkidle")
            page.evaluate(navigate, f"/courses/{course}/classroom?point={body}")
            expect(page.locator('.stage-title h1')).to_have_text("函数与连续（跨两页）")
            page.wait_for_load_state("networkidle")
            expect(page.locator('.lesson-source')).to_have_count(0, timeout=2000)
            expect(toggle).to_have_attribute("aria-expanded", "false")
            assert not requests, requests
        toggle.click()
        expect(page.locator('.lesson-source img')).to_be_visible()
        page.reload(wait_until="networkidle")
        expect(page.locator('.lesson-source')).to_have_count(0)
        checks.append("课堂默认收起且零原页请求；展开/收起恢复讲解宽度；同课堂切点保持用户选择，跨课程 SPA 往返和刷新均重置收起")
    finally:
        page.remove_listener("request", record)


def check_usability(page, context, origin, course, body, checks):
    failures = []
    other_course_id = None
    for name, check in [
        ("import-actions", lambda: check_import_actions(page, context, origin, checks)),
        ("pdf-import-actions", lambda: check_pdf_import_actions(page, context, origin, checks)),
        ("collapsed-classroom", lambda: check_collapsed_classroom(page, origin, course, body, checks, other_course_id)),
    ]:
        try:
            result = check()
            if name == "import-actions":
                other_course_id = result
        except AssertionError as error:
            page.screenshot(path=str(TEMP / f"{name}-failed.png"), animations="disabled")
            failures.append(f"{name}: {error}")
    assert not failures, "\n\n".join(failures)


def main():
    from playwright.sync_api import sync_playwright, expect
    course, cover, body, material = seed()
    api_port, web_port = free_port(), free_port()
    env = dict(os.environ, MASTERY_LAB_PROXY_PORT=str(api_port))
    api = ROOT / "apps/api"
    web = ROOT / "apps/web"
    commands = [([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(api_port)], api),
                ([shutil.which("node"), str(web / "node_modules/vite/bin/vite.js"), "--port", str(web_port)], web)]
    processes, files = [], []
    checks, errors, posts = [], [], []
    origin = f"http://127.0.0.1:{web_port}"
    try:
        for index, (command, cwd) in enumerate(commands):
            output = (TEMP / f"service-{index}.log").open("wb"); files.append(output)
            processes.append(subprocess.Popen(command, cwd=cwd, env=env, stdout=output, stderr=output, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0))
        ready(f"http://127.0.0.1:{api_port}/api/v1/health", processes[0])
        ready(origin, processes[1])
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, channel="chrome")
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda req: posts.append(req.url) if req.method == "POST" and "source-vision" in req.url else None)
            # Never permit requests to any external model endpoint in this test.
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin) else route.abort())
            login = context.request.post(origin + "/api/v1/auth/login", data={"email": "pdf-browser@example.test", "password": "Pdf-browser-fixture-2026!"})
            assert login.status == 200, login.text()
            check_usability(page, context, origin, course, body, checks)
            page.goto(f"{origin}/courses/{course}/classroom?point={body}", wait_until="networkidle")
            page.get_by_role("button", name="展开原页", exact=True).click()
            image = page.locator('.lesson-source img')
            expect(image).to_be_visible()
            page.wait_for_function("document.querySelector('.lesson-source img')?.naturalWidth > 0")
            expect(image).to_have_attribute("alt", "PDF 第 2 页原图")
            image.click()
            expect(page.locator('.el-image-viewer__wrapper')).to_be_visible()
            page.keyboard.press("Escape")
            page.get_by_role("button", name="下一页", exact=True).click()
            expect(image).to_have_attribute("alt", "PDF 第 3 页原图")
            page.get_by_role("button", name="上一页", exact=True).click()
            expect(image).to_have_attribute("alt", "PDF 第 2 页原图")
            assert not posts
            page.screenshot(path=str(TEMP / "classroom.png"), full_page=True)
            checks.append("原页真实图片加载、放大、跨页切换；浏览不触发识图 POST")

            page.goto(f"{origin}/courses/{course}", wait_until="networkidle")
            page.get_by_role("button", name="预览 / 调整页面").click()
            expect(page.get_by_text("参与教学 3 / 3 页")).to_be_visible()
            page.get_by_role("button", name="填入建议（尚未保存）").click()
            expect(page.get_by_text("参与教学 2 / 3 页")).to_be_visible()
            before = context.request.get(f"{origin}/api/v1/courses/{course}/pdf-pages").json()["data"]
            assert before["revision"] == 0 and before["pages"][0]["included"]
            page.get_by_role("button", name="确认保存教学范围", exact=True).click()
            page.get_by_role("button", name="确认保存", exact=True).click()
            expect(page.get_by_text("页面范围已保存，原页与学习记录仍保留")).to_be_visible()
            after = context.request.get(f"{origin}/api/v1/courses/{course}/pdf-pages").json()["data"]
            assert after["revision"] == 1 and not after["pages"][0]["included"]
            page.reload(wait_until="networkidle")
            page.get_by_role("button", name="预览 / 调整页面").click()
            expect(page.get_by_text("参与教学 2 / 3 页")).to_be_visible()
            page.screenshot(path=str(TEMP / "page-review.png"), full_page=True, animations="disabled")
            page.locator(".review-row").first.locator(".el-switch__core").click()
            page.get_by_role("button", name="确认保存教学范围", exact=True).click()
            page.get_by_role("button", name="确认保存", exact=True).click()
            expect(page.get_by_text("页面范围已保存，原页与学习记录仍保留")).to_be_visible()
            restored = context.request.get(f"{origin}/api/v1/courses/{course}/pdf-pages").json()["data"]
            assert restored["revision"] == 2 and restored["pages"][0]["included"]
            checks.append("旧课预览不写入、填建议不写入、显式保存/重载持久化、恢复排除页")

            # UI-only fixture model: backend still has zero models, so no automatic teaching request.
            page.route("**/api/v1/models", lambda route: route.fulfill(json={"code": 0, "message": "fixture", "data": [{"id": 99999, "name": "仅浏览器模拟", "modelName": "mock-vision", "isDefault": True}]}))
            def mocked_vision(route):
                if route.request.method == "POST":
                    route.fulfill(json={"code": 0, "message": "fixture", "data": {"id": 123, "materialId": material, "modelConfigId": 99999, "modelName": "mock-vision", "status": "succeeded", "explanation": "浏览器模拟：函数图像讲解。", "regions": [], "cached": False, "pageNumber": 2}})
                else:
                    route.continue_()
            page.route("**/source-vision", mocked_vision)
            page.goto(f"{origin}/courses/{course}/classroom?point={body}", wait_until="networkidle")
            assert not posts
            page.get_by_role("button", name="展开原页", exact=True).click()
            page.get_by_role("button", name="结合原页讲解", exact=True).click()
            expect(page.get_by_text("浏览器模拟：函数图像讲解。")).to_be_visible()
            assert len(posts) == 1
            checks.append("仅主动点击发送识图 POST（浏览器模拟响应，未调用真实 API）")
            page.route("**/materials/*/content", lambda route: route.abort())
            page.reload(wait_until="networkidle")
            page.get_by_role("button", name="展开原页", exact=True).click()
            page.get_by_role("button", name="刷新原页").click()
            expect(page.locator('.lesson-source .source-error').first).to_contain_text("原图不可用或加载失败")
            checks.append("图片加载失败显示明确提示")
            hidden_pages = [{"pageNumber": item["pageNumber"], "role": item["role"], "included": False} for item in restored["pages"]]
            hidden = context.request.put(f"{origin}/api/v1/courses/{course}/pdf-pages", data={"revision": restored["revision"], "pages": hidden_pages}, headers={"X-CSRF-Token": login.json()["data"]["csrfToken"]})
            assert hidden.status == 200, hidden.text()
            page.goto(f"{origin}/courses/{course}/classroom?point={body}", wait_until="networkidle")
            expect(page.get_by_text("当前没有参与教学的学习点，请在课程详情的 PDF 页面筛选中恢复页面。")).to_be_visible()
            checks.append("全部页面排除后，旧课堂链接明确提示恢复页面而不是添加内容")
            assert not errors, errors
            browser.close()
        result = {"checks": checks, "pageErrors": errors, "visionPosts": len(posts), "realModelCalls": 0, "artifacts": str(TEMP)}
        (TEMP / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
                else:
                    process.terminate(); process.wait(timeout=10)
        for output in files:
            output.close()
        print(f"Isolated artifacts: {TEMP}")


if __name__ == "__main__":
    main()
