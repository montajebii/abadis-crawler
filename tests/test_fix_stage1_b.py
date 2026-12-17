"""Regression tests for stage-1-b fixes (HIGH-01, HIGH-02, G-04, MED-13)."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

FOOTERLINKS_HTML = """<html><body>
<div id="ftLinks">
  <a href="/dehkhoda/">لغت‌نامه دهخدا</a>
  <a href="/moeen/">فرهنگ معین</a>
  <a href="/amid/">فرهنگ فارسی عمید</a>
</div>
</body></html>"""

WORD_LIST_PAGE1_HTML = """<html><body>
<div class="boxLi"><a href="/dehkhoda/سلام/"></a></div>
<div class="boxLi"><a href="/dehkhoda/کتاب/"></a></div>
<div class="paging"><a href="/dehkhoda/?pn=1">1</a><a href="/dehkhoda/?pn=2">2</a></div>
</body></html>"""

WORD_LIST_PAGE2_HTML = """<html><body>
<div class="boxLi"><a href="/dehkhoda/زندگی/"></a></div>
<div class="boxLi"><a href="/dehkhoda/ماشین/"></a></div>
<div class="paging"><a href="/dehkhoda/?pn=1">1</a><a href="/dehkhoda/?pn=2">2</a></div>
</body></html>"""


def _load_script_module(stem: str, alias: str):
    spec = importlib.util.spec_from_file_location(
        alias, REPO_ROOT / "scripts" / f"{stem}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_config(tmp_path: Path, slugs: list[str]) -> None:
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(exist_ok=True)
    payload = {"dictionaries": [{"slug": s} for s in slugs]}
    (cfg_dir / "dictionaries.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )


def _fake_fetch(captured: list[str], sentinel_error: Exception | None = None):
    def fetch(url: str, timeout: int = 20) -> str:
        captured.append(url)
        if "footerlinks" in url:
            return FOOTERLINKS_HTML
        if sentinel_error is not None:
            raise sentinel_error
        if "pn=" in url:
            return WORD_LIST_PAGE2_HTML
        return WORD_LIST_PAGE1_HTML

    return fetch


def test_check_updates_quotes_persian(tmp_path, monkeypatch):
    """repro-verified: pre-fix run at 5fe16ce — assert all("%D8%A7" in u for u in sentinel_urls) fails at tests/test_fix_stage1_b.py:78 (URLs carry raw "ا")."""
    cu = _load_script_module("check_updates", "check_updates_stage1b")
    _write_config(tmp_path, ["dehkhoda", "moeen", "amid"])
    captured: list[str] = []
    monkeypatch.setattr(cu, "fetch", _fake_fetch(captured))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["check_updates.py", "--sample-letters", "ا"])

    rc = cu.main()

    assert rc == 0
    sentinel_urls = [u for u in captured if "footerlinks" not in u]
    assert len(sentinel_urls) == 2  # page 1 + sentinel last page (max_pages=2)
    assert all("%D8%A7" in u for u in sentinel_urls)
    assert all("ا" not in u for u in sentinel_urls)


def test_check_updates_exit_0_clean(tmp_path, monkeypatch):
    """repro-verified: contract guard - passes pre-fix at 5fe16ce (clean run -> 0); HIGH-02 must keep 0."""
    cu = _load_script_module("check_updates", "check_updates_stage1b")
    _write_config(tmp_path, ["dehkhoda", "moeen", "amid"])
    captured: list[str] = []
    monkeypatch.setattr(cu, "fetch", _fake_fetch(captured))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["check_updates.py", "--sample-letters", "ا"])

    rc = cu.main()

    assert rc == 0


def test_check_updates_exit_2_changes(tmp_path, monkeypatch):
    """repro-verified: contract guard - passes pre-fix at 5fe16ce (detected_updates -> 2); HIGH-02 must keep 2."""
    cu = _load_script_module("check_updates", "check_updates_stage1b")
    # "amid" missing from config -> parsed as added -> detected_updates=True
    _write_config(tmp_path, ["dehkhoda", "moeen"])
    captured: list[str] = []
    monkeypatch.setattr(cu, "fetch", _fake_fetch(captured))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["check_updates.py", "--sample-letters", "ا"])

    rc = cu.main()

    assert rc == 2


def test_check_updates_exit_3_error(tmp_path, monkeypatch):
    """repro-verified: pre-fix run at 5fe16ce fails - assert rc == 3 raises `assert 2 == 3` (sentinel error recorded in report samples but detected_updates still returned 2); HIGH-02 makes error precedence return 3."""
    cu = _load_script_module("check_updates", "check_updates_stage1b")
    _write_config(tmp_path, ["dehkhoda", "moeen"])
    captured: list[str] = []
    sentinel_error = RuntimeError("boom: sentinel fetch failed")
    monkeypatch.setattr(cu, "fetch", _fake_fetch(captured, sentinel_error))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["check_updates.py", "--sample-letters", "ا"])

    rc = cu.main()

    # error must win over the detected dictionary addition (added: amid)
    assert rc == 3


def test_metrics_atomic_write(tmp_path, monkeypatch):
    """repro-verified: pre-fix run at 5fe16ce fails - AttributeError: module 'metrics_stage1b' has no attribute 'os' (metrics.py has no os import and no _atomic_write_json); MED-13 adds the helper."""
    metrics = _load_script_module("metrics", "metrics_stage1b")
    out = tmp_path / "reports" / "metrics.json"
    out.parent.mkdir(parents=True)
    out.write_text('{"old": true}', encoding="utf-8")

    def boom(src, dst):
        raise OSError("injected failure before os.replace")

    monkeypatch.setattr(metrics.os, "replace", boom)
    with pytest.raises(OSError, match="injected"):
        metrics._atomic_write_json(out, {"new": 1})
    monkeypatch.undo()

    # failure path: old content intact, no leftover tmp file
    assert out.read_text(encoding="utf-8") == '{"old": true}'
    assert list(out.parent.iterdir()) == [out]

    # success path: new content lands atomically
    metrics._atomic_write_json(out, {"new": 1})
    assert json.loads(out.read_text(encoding="utf-8")) == {"new": 1}
