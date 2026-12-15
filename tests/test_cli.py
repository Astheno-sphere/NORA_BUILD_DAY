"""CLI helpers: data release pull with ./ tar prefixes."""

from __future__ import annotations

import json
import shutil
import tarfile

from nbd import cli


def test_pull_data_strips_dot_slash_from_release_tar(tmp_path, monkeypatch, capsys):
    src = tmp_path / "src"
    (src / "cache").mkdir(parents=True)
    (src / "registry").mkdir(parents=True)
    (src / "cache" / "sample.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
    (src / "registry" / "companies_registry.json").write_text(
        json.dumps({"company": "demo"}), encoding="utf-8"
    )
    tgz = tmp_path / "nbd-cache.tar.gz"
    with tarfile.open(tgz, "w:gz") as tf:
        tf.add(src / "cache" / "sample.json", arcname="./cache/sample.json")
        tf.add(src / "registry" / "companies_registry.json", arcname="./registry/companies_registry.json")

    cache = tmp_path / "cache_out"
    registry = tmp_path / "companies_registry.json"
    monkeypatch.setenv("NBD_CACHE_DIR", str(cache))
    monkeypatch.setattr(cli.co, "REGISTRY", registry)
    monkeypatch.setattr(cli.shutil, "which", lambda _: None)
    monkeypatch.setattr(cli.urllib.request, "urlretrieve", lambda url, dest: shutil.copyfile(tgz, dest))

    assert cli.main(["pull-data"]) == 0
    assert json.loads((cache / "sample.json").read_text(encoding="utf-8")) == {"ok": True}
    assert json.loads(registry.read_text(encoding="utf-8")) == {"company": "demo"}
    out = capsys.readouterr().out
    assert "pulled 1 cached responses" in out
    assert "company registry" in out
