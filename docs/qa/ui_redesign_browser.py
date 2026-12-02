from pathlib import Path

from playwright.sync_api import sync_playwright


BASE_URL = "http://127.0.0.1:5173"
EVIDENCE_DIR = Path(__file__).parent / "ui-redesign-evidence"
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

ROUTES = {
    "/": "今天，想从哪里开始？",
    "/courses": "我的课程",
    "/learning": "学习记录与报告",
    "/learning/mistakes": "错题与薄弱点",
    "/courses/import": "导入学习资料",
    "/models": "模型配置",
    "/settings": "设置",
}


def check_no_horizontal_overflow(page, width):
    dimensions = page.evaluate(
        "() => ({ viewport: document.documentElement.clientWidth, body: document.body.scrollWidth })"
    )
    assert dimensions["body"] <= dimensions["viewport"], (width, page.url, dimensions)


def main():
    page_errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        desktop = browser.new_page(viewport={"width": 1440, "height": 1000})
        desktop.on("pageerror", lambda error: page_errors.append(str(error)))

        for route, expected_heading in ROUTES.items():
            desktop.goto(f"{BASE_URL}{route}", wait_until="networkidle")
            heading = desktop.locator(".welcome-title") if route == "/" else desktop.locator("h2").first
            actual_heading = heading.inner_text()
            assert actual_heading == expected_heading, (route, actual_heading)
            check_no_horizontal_overflow(desktop, 1440)
            print(f"PASS desktop {route}: {actual_heading}")

        desktop.goto(BASE_URL, wait_until="networkidle")
        assert desktop.locator("html").get_attribute("data-theme") == "light"
        desktop.get_by_role("button", name="切换到深色主题").click()
        assert desktop.locator("html").get_attribute("data-theme") == "dark"
        desktop.get_by_role("button", name="切换到浅色主题").click()
        assert desktop.locator("html").get_attribute("data-theme") == "light"
        desktop.screenshot(path=str(EVIDENCE_DIR / "dashboard-desktop.png"), full_page=True)
        print("PASS theme toggle: light -> dark -> light")

        desktop.goto(BASE_URL, wait_until="networkidle")
        resume_button = desktop.get_by_role("button", name="继续上次学习")
        assert resume_button.count() == 1
        resume_button.click()
        desktop.wait_for_url("**/courses/*/classroom*")
        desktop.locator(".classroom").wait_for()
        assert desktop.locator(".catalog").count() == 1
        assert desktop.locator(".conversation").count() == 1
        check_no_horizontal_overflow(desktop, 1440)
        classroom_url = desktop.url
        print("PASS resume flow: dashboard opens course classroom")

        tablet = browser.new_page(viewport={"width": 768, "height": 1024})
        for route in ("/", "/courses", "/learning", "/courses/import"):
            tablet.goto(f"{BASE_URL}{route}", wait_until="networkidle")
            check_no_horizontal_overflow(tablet, 768)
        print("PASS tablet layouts: 768px, four representative routes")

        mobile = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=1)
        mobile.on("pageerror", lambda error: page_errors.append(str(error)))
        mobile.goto(BASE_URL, wait_until="networkidle")
        check_no_horizontal_overflow(mobile, 390)
        mobile.screenshot(path=str(EVIDENCE_DIR / "dashboard-mobile.png"), full_page=True)
        mobile.get_by_role("button", name="打开导航").click()
        assert mobile.locator(".mobile-menu-button").get_attribute("aria-expanded") == "true"
        assert mobile.locator(".mobile-nav-backdrop").count() == 1
        mobile.get_by_role("link", name="我的课程").click()
        mobile.locator(".mobile-nav-backdrop").wait_for(state="detached")
        assert mobile.locator(".mobile-nav-backdrop").count() == 0
        assert mobile.locator("h2").first.inner_text() == "我的课程"
        check_no_horizontal_overflow(mobile, 390)
        print("PASS mobile navigation: drawer opens, navigates, and closes")

        for route in ROUTES:
            mobile.goto(f"{BASE_URL}{route}", wait_until="networkidle")
            check_no_horizontal_overflow(mobile, 390)
        print("PASS mobile layouts: 390px, all seven core routes without horizontal overflow")

        mobile.goto(classroom_url, wait_until="networkidle")
        mobile.locator(".classroom").wait_for()
        check_no_horizontal_overflow(mobile, 390)
        assert mobile.get_by_role("button", name="打开课程目录").is_visible()
        mobile.get_by_role("button", name="打开课程目录").click()
        assert mobile.locator(".catalog.open").count() == 1
        print("PASS classroom mobile: catalog opens as a drawer without horizontal overflow")

        assert not page_errors, page_errors
        print("PASS browser runtime: no uncaught page errors")
        browser.close()


if __name__ == "__main__":
    main()
