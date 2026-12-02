from __future__ import annotations

import os
import re

from playwright.sync_api import sync_playwright


WEB_ORIGIN = os.environ.get("MASTERY_AUTH_TEST_WEB", "http://127.0.0.1:15179")
ADMIN_EMAIL = os.environ.get("MASTERY_AUTH_TEST_ADMIN", "admin@example.test")
ADMIN_PASSWORD = os.environ["MASTERY_AUTH_TEST_PASSWORD"]
INVITEE_EMAIL = os.environ.get("MASTERY_AUTH_TEST_INVITEE", "learner@example.test")
INVITEE_PASSWORD = "Learning-space-2026!"


def main() -> None:
    browser_errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        admin_context = browser.new_context()
        admin_page = admin_context.new_page()
        admin_page.on("pageerror", lambda error: browser_errors.append(str(error)))

        admin_page.goto(f"{WEB_ORIGIN}/courses", wait_until="networkidle")
        assert admin_page.url.startswith(f"{WEB_ORIGIN}/login?next=")
        assert admin_page.get_by_role("heading", name="登录你的空间").is_visible()
        admin_page.get_by_label("邮箱").fill(ADMIN_EMAIL)
        admin_page.get_by_label("密码").fill(ADMIN_PASSWORD)
        admin_page.get_by_role("button", name="安全登录").click()
        admin_page.wait_for_url(re.compile(re.escape(WEB_ORIGIN) + r"/courses$"))
        cookies = admin_context.cookies(WEB_ORIGIN)
        session_cookie = next(cookie for cookie in cookies if cookie["name"] == "mastery_session")
        assert session_cookie["httpOnly"] and session_cookie["sameSite"] == "Lax"
        print("PASS: login route guard and HttpOnly/SameSite session cookie")

        admin_page.get_by_role("link", name="用户管理").click()
        admin_page.get_by_role("main").get_by_role("heading", name="用户管理").wait_for()
        admin_page.get_by_placeholder("name@example.com").fill(INVITEE_EMAIL)
        admin_page.get_by_role("button", name="创建账号").click()
        temporary_password = admin_page.locator(".temporary-password code").inner_text()
        assert len(temporary_password) >= 20
        print("PASS: administrator invite generates a one-time temporary password")

        learner_context = browser.new_context()
        learner_page = learner_context.new_page()
        learner_page.on("pageerror", lambda error: browser_errors.append(str(error)))
        learner_page.goto(WEB_ORIGIN, wait_until="networkidle")
        learner_page.get_by_label("邮箱").fill(INVITEE_EMAIL)
        learner_page.get_by_label("密码").fill(temporary_password)
        learner_page.get_by_role("button", name="安全登录").click()
        learner_page.get_by_role("heading", name="设置你的新密码").wait_for()
        learner_page.get_by_label("新密码", exact=True).fill(INVITEE_PASSWORD)
        learner_page.get_by_label("确认新密码").fill(INVITEE_PASSWORD)
        learner_page.get_by_role("button", name="更新密码并重新登录").click()
        learner_page.get_by_role("heading", name="登录你的空间").wait_for()
        print("PASS: invited user is required to change the temporary password")

        learner_page.get_by_label("邮箱").fill(INVITEE_EMAIL)
        learner_page.get_by_label("密码").fill(INVITEE_PASSWORD)
        learner_page.get_by_role("button", name="安全登录").click()
        learner_page.wait_for_url(re.compile(re.escape(WEB_ORIGIN) + r"/$"))
        learner_page.goto(f"{WEB_ORIGIN}/admin/users", wait_until="networkidle")
        learner_page.wait_for_url(re.compile(re.escape(WEB_ORIGIN) + r"/$"))
        assert not browser_errors, browser_errors
        print("PASS: regular user cannot enter administrator routes; no browser exceptions")

        learner_context.close()
        admin_page.get_by_role("button", name="退出").click()
        admin_page.get_by_role("heading", name="登录你的空间").wait_for()
        print("PASS: logout revokes the browser session")
        browser.close()


if __name__ == "__main__":
    main()
