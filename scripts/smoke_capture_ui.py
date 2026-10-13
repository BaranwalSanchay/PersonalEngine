"""Browser smoke for Quick Add with a disposable SQLite database."""

import os
import subprocess
import tempfile
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from playwright.sync_api import sync_playwright


def main() -> None:
    edge = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        environment = os.environ.copy()
        environment.update(
            DATABASE_URL=f"sqlite:///{(Path(directory) / 'capture.db').as_posix()}",
            ENABLE_REMINDER_SCHEDULER="false",
            ENABLE_RECURRENCE_SCHEDULER="false",
            ENABLE_VOICE="true",
        )
        old_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = environment["DATABASE_URL"]
        try:
            command.upgrade(Config("alembic.ini"), "head")
        finally:
            if old_url is None:
                os.environ.pop("DATABASE_URL")
            else:
                os.environ["DATABASE_URL"] = old_url
        process = subprocess.Popen(
            [
                ".venv/Scripts/python.exe",
                "-m",
                "uvicorn",
                "app.main:app",
                "--port",
                "8767",
            ],
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    executable_path=str(edge), headless=True
                )
                try:
                    page = browser.new_page(viewport={"width": 390, "height": 844})
                    page.add_init_script(
                        """if (navigator.mediaDevices) {
                          Object.defineProperty(
                            navigator.mediaDevices, 'getUserMedia', {
                              value: async () => {
                                const error = new Error('Denied');
                                error.name = 'NotAllowedError';
                                throw error;
                              }
                            }
                          );
                        }"""
                    )
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    for _ in range(40):
                        try:
                            page.goto("http://127.0.0.1:8767/quick-add", timeout=1000)
                            break
                        except Exception:
                            time.sleep(0.25)
                    page.get_by_role("button", name="Record voice").click()
                    assert (
                        "denied" in page.locator("#voice-status").inner_text().lower()
                    )
                    page.evaluate(
                        """window.showCapturePreview({
                          transcript: 'Read paper tomorrow 8 AM',
                          preview: {
                            raw_text: 'Read paper tomorrow 8 AM', kind: 'task',
                            title: 'Read paper', priority: 'medium',
                            deadline: '2026-10-09T02:30:00Z', scheduled_start: null,
                            reminder_at: null, estimated_minutes: null,
                            tags: [], project: null, context: null, recurrence: null,
                            ambiguities: [], confidence: {}, suggested_action: 'create'
                          }
                        }, 'voice')"""
                    )
                    assert (
                        page.locator("#capture-text").input_value()
                        == "Read paper tomorrow 8 AM"
                    )
                    assert page.locator("#capture-preview").is_visible()
                    page.locator("#capture-text").fill("Call professor tomorrow")
                    page.get_by_role("button", name="Preview").click()
                    page.locator("#capture-ambiguities").wait_for(state="visible")
                    assert (
                        "Check these details"
                        in page.locator("#capture-ambiguities").inner_text()
                    )
                    page.get_by_role("button", name="Keep original in Inbox").click()
                    page.locator("#capture-result").wait_for(state="visible")
                    assert page.locator("#capture-result").is_visible()
                    page.get_by_role("button", name="Undo").click()
                    page.get_by_text("Capture undone.").wait_for(state="visible")
                    page.evaluate("navigator.serviceWorker.ready")
                    page.reload()
                    assert page.evaluate("Boolean(navigator.serviceWorker.controller)")
                    page.context.set_offline(True)
                    page.goto("http://127.0.0.1:8767/quick-add")
                    assert page.locator("#offline-indicator").is_visible()
                    page.locator("#capture-text").fill("Offline sample tomorrow 8 AM")
                    page.get_by_role("button", name="Preview").click()
                    page.get_by_text("Saved on this device.", exact=False).wait_for()
                    assert page.locator("#capture-queue-list li").count() == 1
                    page.context.set_offline(False)
                    page.locator("#capture-queue").wait_for(state="hidden")
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= window.innerWidth"
                    )
                    page.goto("http://127.0.0.1:8767/calendar/ics")
                    assert page.get_by_role(
                        "heading", name="Import and export ICS"
                    ).is_visible()
                    page.locator('input[name="file"]').set_input_files(
                        "tests/fixtures/basic_calendar.ics"
                    )
                    page.get_by_role("button", name="Import events").click()
                    assert page.get_by_text("2 added", exact=False).is_visible()
                    page.set_viewport_size({"width": 1365, "height": 900})
                    manifest = page.evaluate(
                        "async () => (await fetch('/manifest.webmanifest')).json()"
                    )
                    assert manifest["display"] == "standalone"
                    assert manifest["share_target"]["action"] == "/quick-add"
                    assert len(manifest["icons"]) == 2
                    cdp = page.context.new_cdp_session(page)
                    app_manifest = cdp.send("Page.getAppManifest")
                    assert not app_manifest["errors"], app_manifest["errors"]
                    installability = cdp.send("Page.getInstallabilityErrors")
                    app_errors = [
                        item
                        for item in installability["installabilityErrors"]
                        if item["errorId"] != "in-incognito"
                    ]
                    assert not app_errors, app_errors
                    assert not errors, errors
                finally:
                    browser.close()
        finally:
            process.terminate()
            process.wait(timeout=10)
            time.sleep(0.5)


if __name__ == "__main__":
    main()
