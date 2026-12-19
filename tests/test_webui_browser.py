"""Optional real-browser control plane checks (requires Playwright + Chromium).

Run offline: NBD_BROWSER_TEST=1 python -m pytest -q tests/test_webui_browser.py
The default CI skips this integration suite unless explicitly enabled.
"""
import os
import shutil
import threading

import pytest

browser_api = pytest.importorskip("playwright.sync_api")
chromium = shutil.which("chromium") or shutil.which("google-chrome")
pytestmark = pytest.mark.skipif(chromium is None or os.getenv("NBD_BROWSER_TEST") != "1",
                                reason="Set NBD_BROWSER_TEST=1 with working Chromium to exercise the browser")


def test_console_filters_and_rechecks_actual_method_result(tmp_path, monkeypatch):
    from nbd import system, web

    monkeypatch.setenv("NBD_OFFLINE", "1")
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path / "out"))
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path / "empty-cache"))
    run = system.run_workflow("fusen")
    assert run["all_passed"]
    assert run["science"]["review_eligible"] is False
    assert len(run["surface"]["rows"]) >= 2

    server = web.make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with browser_api.sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chromium, headless=True, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_address[1]}/")
            page.locator(".cap-card").first.wait_for()
            count = page.locator(".cap-card").count()
            assert count >= 20
            page.locator("#cap-integration").select_option("connector_implemented")
            assert page.locator(".cap-card").count() == 3
            assert page.locator(".cap-state").all_inner_texts() == ["Connector implemented"] * 3
            page.locator("#cap-query").fill("crossref")
            assert page.locator(".cap-card").count() == 1
            assert "Crossref" in page.locator(".cap-card h3").inner_text()
            page.locator("#cap-query").fill("definitely-no-resource")
            assert page.locator(".cap-empty").is_visible()
            page.locator("#cap-query").fill("")
            page.locator("#cap-integration").select_option("")
            assert page.locator(".cap-card").count() == count

            assert "Not operationally approved" in page.locator(".science-panel").inner_text()
            assert "Hash checks passed" in page.locator(".science-panel").inner_text()
            assert "raw input" in page.locator(".science-panel").inner_text()
            assert page.locator("[data-plot-point]").count() == len(run["surface"]["rows"])
            page.locator("[data-scenario='1']").click()
            assert page.locator("[data-scenario='1']").get_attribute("aria-pressed") == "true"
            result = page.locator("[data-scenario-result]").inner_text()
            assert "Selected minus reference" in result
            page.locator("[data-scenario-reference]").select_option("1")
            assert "Selected minus reference: 0" in page.locator("[data-scenario-result]").inner_text()

            page.set_viewport_size({"width": 390, "height": 844})
            # No horizontally overflowing page; individual card tables are contained.
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            result_table = tmp_path / "out" / "system" / run["run_id"] / "result.csv"
            result_table.write_text(result_table.read_text() + "\nchanged")
            page.locator("[data-recheck-science]").click()
            page.get_by_text("Report withheld", exact=True).wait_for()
            assert page.locator(".kpi").count() == 0
            assert page.locator(".scenario-plot").count() == 0
            assert "Integrity failed" in page.locator(".science-panel").inner_text()
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
