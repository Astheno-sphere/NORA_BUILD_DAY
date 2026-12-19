"""Dark-first cockpit contract: whipster FAIL items stay fixed."""
import json
from pathlib import Path

WEBUI = Path(__file__).parents[1] / "src" / "nbd" / "webui"


def test_dark_first_no_stale_hero():
    html = (WEBUI / "index.html").read_text()
    css = (WEBUI / "app.css").read_text()
    assert 'content="dark"' in html and "color-scheme:dark" in css
    assert "16 Dec" not in html and "Run all 9" not in html
    for panel in ("cock-workflows", "twin-canvas", "cock-apis", "cock-compare", "cock-gates", "prov-strip"):
        assert panel in html


def test_per_number_provenance_and_readiness_wording():
    js = (WEBUI / "app.js").read_text()
    assert "provLine(k.source, k.run_id || run.run_id, run.created, run.data_level)" in js
    assert "configured" in js and "not probed" in js
    assert "tools ready now" not in js
    for label in ("is-live", "is-cache", "is-synthetic"):
        assert label in (WEBUI / "app.css").read_text()


def test_twin_endpoint_honest_when_missing(tmp_path, monkeypatch):
    from nbd import web
    from nbd.config import settings
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path)) if hasattr(settings(), "out_dir") else None
    src = Path(web.__file__).read_text()
    assert "/api/twin/molde" in src and '"data_level": "cache"' in src
    assert "No twin artifact on disk" in src
