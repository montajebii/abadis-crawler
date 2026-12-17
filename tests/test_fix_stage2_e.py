"""Regression tests for stage-2 sub-agent E fixes (HIGH-04, LOW-11, MED-20).

repro-verified on base 34ff7fa (pre-reboot run 2026-11-21, re-reproduced
2026-11-22 before any fix was applied): the E test file failed 3 of 4 tests —
test_export_writes_atomically (DID NOT raise / final file existed),
test_export_round_trip_utf8sig (BOM assertion), test_merge_deterministic
(sha256 mismatch). Captured via pytest -q tests/test_fix_stage2_e.py before
any fix. The remaining test is contract-documenting (at-least-once), stated
in its docstring.
"""
from __future__ import annotations

import csv
import hashlib
import sqlite3
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import crawler.exporter as exporter_mod
from crawler.exporter import export_csv

SCHEMA_PATH = REPO_ROOT / "db" / "schema.sql"


HEADER = [
    "word_canonical", "word_display", "word_pronunciation",
    "word_english_mean", "source_key", "source_title", "definition_text",
]


def _conn(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "local.db"), isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        conn.executescript(f.read())
    return conn


def _seed_done_word(conn, canonical="آب", defs=(("dehkhoda", "def one"),)):
    cur = conn.execute(
        "INSERT INTO words (canonical, display_form) VALUES (?, ?)",
        (canonical, canonical),
    )
    wid = cur.lastrowid
    for key, text in defs:
        conn.execute(
            "INSERT INTO definitions (word_id, source_key, source_title, content_text)"
            " VALUES (?, ?, ?, ?)",
            (wid, key, key, text),
        )
    conn.execute(
        "INSERT INTO word_queue (word_id, status, updated_at)"
        " VALUES (?, 'done', datetime('now'))",
        (wid,),
    )
    return wid


def test_export_writes_atomically(tmp_path, monkeypatch):
    """repro-verified: on base 34ff7fa export_csv wrote directly to the final
    path — with os.replace injected to fail, the injected error did NOT
    propagate (DID NOT FAIL) and the final file existed anyway. Post-fix:
    tmp→fsync→replace order makes the injected failure abort cleanly with no
    final file and no epoch update.
    """
    conn = _conn(tmp_path)
    _seed_done_word(conn)

    def boom(src, dst):
        raise OSError("injected replace failure")

    monkeypatch.setattr(exporter_mod.os, "replace", boom)
    with pytest.raises(OSError, match="injected replace failure"):
        export_csv(conn, tmp_path / "out.csv")

    final = tmp_path / "out.csv"
    assert not final.exists()  # final file NOT created
    leftovers = [p for p in tmp_path.iterdir() if p.name.startswith("out.csv.tmp")]
    assert leftovers == []  # tmp removed
    epoch = conn.execute(
        "SELECT metric_value FROM crawl_metrics WHERE metric_key='last_export_epoch'"
    ).fetchone()
    assert epoch is None  # epoch NOT updated


def test_export_idempotent_after_crash(tmp_path, monkeypatch):
    """Contract-documenting test for the at-least-once window documented in
    the module docstring: replace succeeded but the epoch transaction never
    committed → the next export re-emits identical rows. NOT reproducible as
    a failure on pre-fix code (that behavior is unchanged by this fix).
    """
    conn = _conn(tmp_path)
    _seed_done_word(conn)

    monkeypatch.setattr(
        exporter_mod, "_set_last_export", lambda conn, epoch: None
    )

    out1 = tmp_path / "a.csv"
    n1 = export_csv(conn, out1)
    assert n1 == 1

    out2 = tmp_path / "b.csv"
    n2 = export_csv(conn, out2)
    assert n2 == 1  # second run re-emits the same rows (at-least-once)
    body1 = out1.read_text(encoding="utf-8-sig").splitlines()[1:]
    body2 = out2.read_text(encoding="utf-8-sig").splitlines()[1:]
    assert body1 == body2


def test_export_round_trip_utf8sig(tmp_path):
    """repro-verified: on base 34ff7fa the export used encoding='utf-8' —
    the BOM assertion (file starts with b'\xef\xbb\xbf') failed. Captured
    pre-fix. Post-fix: utf-8-sig writes the BOM and round-trips byte-exact.
    """
    conn = _conn(tmp_path)
    _seed_done_word(conn)

    out = tmp_path / "bom.csv"
    n = export_csv(conn, out)
    assert n == 1

    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # BOM present

    with open(out, "r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    assert rows[0] == exporter_mod.CSV_COLUMNS
    assert rows[1][0] == "آب"
    assert rows[1][4] == "dehkhoda"

    # lineterminator="\n": no CRLF anywhere in the body.
    assert b"\r\n" not in raw


def test_merge_deterministic(tmp_path):
    """repro-verified: on base 34ff7fa two consecutive merge_and_build runs
    from identical inputs produced DIFFERENT sha256 (schema datetime('now')
    defaults stamp fetched_at/first_seen_at with wall-clock seconds;
    baseline audit measured the iterdump delta). Captured pre-fix.
    Post-fix: deterministic timestamp (option b) → identical sha256.
    """
    raw = tmp_path / "raw"
    raw.mkdir()
    stem = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f4a5b6c7d8e9f0a1b2"
    (raw / f"{stem}_20261121_101500.csv").write_text(
        "word_canonical,word_display,word_pronunciation,word_english_mean,"
        "source_key,source_title,definition_text\n"
        "آب,آب,,water,dehkhoda,لغتنامه,آب یعنی مایع شفاف\n"
        "آب,آب,,water,moeeen,لغتنامه,آب مایع بودن\n",
        encoding="utf-8",
        newline="",
    )

    import time

    import merge_and_build as mb

    out1 = tmp_path / "one.db"
    out2 = tmp_path / "two.db"
    for out in (out1, out2):
        conn = mb.init_db(out)
        try:
            mb.merge_into_db(conn, mb.collect_rows(raw))
        finally:
            conn.close()
        time.sleep(1.2)  # force the second build across a wall-clock second

    h1 = hashlib.sha256(out1.read_bytes()).hexdigest()
    h2 = hashlib.sha256(out2.read_bytes()).hexdigest()
    assert h1 == h2
