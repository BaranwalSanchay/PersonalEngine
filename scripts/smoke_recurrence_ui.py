"""Visual smoke for recurring task setup against a disposable local database."""

from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> None:
    edge = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    output = Path("tmp")
    output.mkdir(exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=str(edge), headless=True)
        page = browser.new_page(viewport={"width": 1365, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto("http://127.0.0.1:8765/tasks/new")
        page.locator('input[name="title"]').fill("Visual recurrence sample")
        page.locator('input[name="deadline"]').fill("2026-10-12T09:00")
        page.get_by_role("button", name="Create task").click()
        task_url = page.url
        page.goto(task_url + "/recurrence")
        assert page.get_by_role("heading", name="Repeat task").is_visible()
        page.screenshot(
            path=str(output / "recurrence-form-desktop.png"), full_page=True
        )
        page.get_by_role("button", name="Start repeating").click()
        assert page.get_by_role("heading", name="Occurrences").is_visible()
        page.screenshot(
            path=str(output / "recurrence-series-desktop.png"), full_page=True
        )
        page.set_viewport_size({"width": 390, "height": 844})
        page.screenshot(
            path=str(output / "recurrence-series-mobile.png"), full_page=True
        )
        assert not errors, errors
        browser.close()
    print("Saved recurrence screenshots in tmp/")


if __name__ == "__main__":
    main()
