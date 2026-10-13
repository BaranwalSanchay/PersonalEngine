"""Capture task pages for manual visual review using installed Microsoft Edge."""

from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> None:
    edge = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    output = Path("tmp")
    output.mkdir(exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=str(edge), headless=True)
        page = browser.new_page(viewport={"width": 1365, "height": 900})
        page.goto("http://127.0.0.1:8765/tasks")
        page.screenshot(path=str(output / "tasks-desktop.png"), full_page=True)
        page.goto("http://127.0.0.1:8765/tasks/new")
        page.screenshot(path=str(output / "task-form-desktop.png"), full_page=True)
        page.goto("http://127.0.0.1:8765/tasks/grid")
        page.screenshot(path=str(output / "task-grid-desktop.png"), full_page=True)
        for name in (
            "today",
            "projects",
            "inbox",
            "upcoming",
            "analytics",
            "review",
            "data",
        ):
            page.goto(f"http://127.0.0.1:8765/{name}")
            assert page.locator("h1").count() == 1
            page.screenshot(path=str(output / f"{name}-desktop.png"), full_page=True)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto("http://127.0.0.1:8765/calendar")
        page.wait_for_timeout(600)
        assert not errors, errors
        page.locator("#calendar button").filter(has_text="Week").first.wait_for()
        page.wait_for_timeout(500)
        assert page.locator("#calendar-error").is_hidden()
        page.screenshot(path=str(output / "calendar-desktop.png"), full_page=True)
        assert page.locator("#calendar button").filter(has_text="Month").count() >= 1
        assert page.locator("#calendar button").filter(has_text="List").count() >= 1
        assert not errors, errors
        page.goto("http://127.0.0.1:8765/reminders")
        page.screenshot(path=str(output / "reminders-desktop.png"), full_page=True)
        page.locator("#notification-toggle").click()
        assert page.locator("#notification-panel").is_visible()
        blocked = browser.new_page()
        blocked.add_init_script(
            "window.Notification = class Notification {}; "
            "Object.defineProperty(window.Notification, 'permission', "
            "{get: () => 'denied'});"
        )
        blocked.goto("http://127.0.0.1:8765/reminders")
        assert (
            "Browser alerts are blocked"
            in blocked.locator("#notification-permission-message").inner_text()
        )
        blocked.close()
        page.set_viewport_size({"width": 390, "height": 844})
        for name in (
            "tasks",
            "today",
            "projects",
            "tasks/grid",
            "calendar",
            "reminders",
        ):
            page.goto(f"http://127.0.0.1:8765/{name}")
            filename = name.replace("/", "-")
            page.screenshot(path=str(output / f"{filename}-mobile.png"), full_page=True)
        browser.close()
    print("Saved UI smoke screenshots in tmp/")


if __name__ == "__main__":
    main()
