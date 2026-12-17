"""Regression tests for stage-2 F-state fixes (MED-13 + maintainer extra)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from crawler.state import DeviceState, load_or_create_state, save_state

SCRIPTS_DIR = REPO_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import check_updates


def _sample_state(device_id: str = "dev-1") -> DeviceState:
    return DeviceState(
        device_id=device_id,
        shard_index=0,
        shard_count=1,
        aimd_min=2.0,
        aimd_max=5.0,
        success_streak=3,
        consecutive_429=0,
        total_requests=10,
        total_words_done=4,
    )


def test_state_atomic_write(tmp_path, monkeypatch):
    """repro-verified: on pre-fix base 34ff7fa this test failed with
    AttributeError: module 'crawler.state' has no attribute 'os' — state.py
    had no os import and save_state wrote through a plain open() (no
    tmpfile/replace/fsync). Captured via pytest -q tests/test_fix_stage2_state.py
    before any fix was applied (pre-reboot run, 2026-11-21).
    """
    path = tmp_path / "device_state.json"
    save_state(_sample_state(), path)
    good = path.read_text(encoding="utf-8")

    import crawler.state as state_mod

    real_replace = state_mod.os.replace

    def boom(*a, **k):
        raise OSError("simulated crash before replace")

    monkeypatch.setattr(state_mod.os, "replace", boom)
    with pytest.raises(OSError, match="simulated crash"):
        save_state(_sample_state(device_id="dev-2"), path)
    monkeypatch.setattr(state_mod.os, "replace", real_replace)

    assert path.read_text(encoding="utf-8") == good  # old content intact
    assert list(tmp_path.iterdir()) == [path]  # no tmp residue


def test_state_corrupt_recovery(tmp_path, caplog):
    """repro-verified: on pre-fix base 34ff7fa this test failed with
    json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
    — the loader hard-crashed on a corrupt state file (the exact MED-13
    defect). Captured via pytest -q tests/test_fix_stage2_state.py before
    any fix was applied (pre-reboot run, 2026-11-21).
    """
    import logging

    path = tmp_path / "device_state.json"
    path.write_text("garbage{", encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="abadis.crawler.state"):
        state = load_or_create_state(path, device_id="dev-9")
    assert state.device_id == "dev-9"
    assert state.total_requests == 0  # fresh defaults, not the garbage file
    corrupt = list(tmp_path.glob("device_state.json.corrupt.*"))
    assert len(corrupt) == 1  # quarantined sibling exists
    assert corrupt[0].read_text(encoding="utf-8") == "garbage{"


def test_updates_json_atomic_write(tmp_path, monkeypatch):
    """repro-verified: on pre-fix base 34ff7fa this test failed with
    AttributeError: module 'scripts.check_updates' has no attribute
    '_atomic_write_json' — the updates.json write went through
    Path.write_text (scripts/check_updates.py:98-102), non-atomic.
    Captured via pytest -q tests/test_fix_stage2_state.py before any fix
    was applied (pre-reboot run, 2026-11-21).
    """
    out = tmp_path / "updates.json"
    out.write_text('{"old": true}', encoding="utf-8")

    def boom(*a, **k):
        raise OSError("simulated crash before replace")

    monkeypatch.setattr(check_updates.os, "replace", boom)
    with pytest.raises(OSError, match="simulated crash"):
        check_updates._atomic_write_json(out, {"new": "report"})
    monkeypatch.undo()

    # Contract: failed write leaves the previous report intact, no tmp left.
    assert out.read_text(encoding="utf-8") == '{"old": true}'
    assert list(tmp_path.iterdir()) == [out]

    assert check_updates._atomic_write_json(out, {"new": "report"}) is True
    assert json.loads(out.read_text(encoding="utf-8")) == {"new": "report"}
