"""Admin save must persist on the server and survive tab switches and other visitors."""

from __future__ import annotations

import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

from mock_hm_api import ADMIN_PASSWORD, TRAININGS, serve

ROOT = Path(__file__).resolve().parents[1]
TITLE = "ТестСервер"


class SiteHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, directory=None, api_base="", **kwargs):
        self.api_base = api_base
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, format, *args):  # noqa: A003
        return

    def do_GET(self):  # noqa: N802
        if self.path.split("?", 1)[0] == "/config.js":
            body = (
                "window.HM_CONFIG = {"
                f'apiBase: "{self.api_base}", coachPhone: "", coachEmail: ""'
                "};"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()


def _start(server: ThreadingHTTPServer) -> threading.Thread:
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return thread


def test_saved_training_survives_tab_switch_and_other_visitor():
    TRAININGS.clear()
    api = serve()
    _start(api)
    api_base = f"http://127.0.0.1:{api.server_address[1]}"

    def site_handler(*args, **kwargs):
        return SiteHandler(*args, api_base=api_base, **kwargs)

    site = ThreadingHTTPServer(("127.0.0.1", 0), site_handler)
    _start(site)
    site_base = f"http://127.0.0.1:{site.server_address[1]}"

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            admin = browser.new_page(viewport={"width": 390, "height": 844})
            admin.goto(f"{site_base}/?ilya=1", wait_until="networkidle")
            admin.fill("#admin-pass", ADMIN_PASSWORD)
            admin.click("#save-admin")
            admin.wait_for_selector("text=Выйти")
            admin.click('[aria-label="Назад"]')
            admin.click('[data-go="tab:train"]')
            admin.wait_for_selector('[data-day="31"]')
            admin.click('[data-day="31"]')
            admin.click('[data-add="1"]')
            admin.fill("#ed-title", TITLE)
            admin.fill("#ed-date", "2026-12-31")
            admin.fill("#ed-time", "18:00")
            admin.fill("#ed-place", "Лыжня Лазутиной, Одинцово")
            admin.fill("#ed-min", "60")
            admin.fill("#ed-cap", "12")
            admin.click("#save-edit")
            admin.wait_for_selector(f"text={TITLE}")
            assert TITLE in admin.inner_text("#screen")

            admin.click('[data-go="tab:review"]')
            admin.click('[data-go="tab:train"]')
            admin.wait_for_selector('[data-day="31"]')
            admin.click('[data-day="31"]')
            admin.wait_for_selector(f"text={TITLE}")
            assert TITLE in admin.inner_text("#screen")

            visitor = browser.new_page(viewport={"width": 390, "height": 844})
            visitor.goto(f"{site_base}/", wait_until="networkidle")
            visitor.click('[data-go="tab:train"]')
            visitor.wait_for_selector('[data-day="31"]')
            visitor.click('[data-day="31"]')
            visitor.wait_for_selector(f"text={TITLE}")
            assert TITLE in visitor.inner_text("#screen")
            browser.close()
    finally:
        site.shutdown()
        api.shutdown()
        TRAININGS.clear()
