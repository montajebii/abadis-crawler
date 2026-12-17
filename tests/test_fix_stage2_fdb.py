"""Regression tests for stage-2 F-db fixes.

MED-03: transaction() reentrancy via SAVEPOINT.
MED-04: schema.sql empty_retries in CREATE TABLE + idempotent db.py migration.
LOW-03: TODO comment pinned by test_init_schema_idempotent presence.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from crawler import db

SCHEMA_PATH = REPO_ROOT / "db" / "schema.sql"


def test_transaction_reentrant(tmp_path):
    """repro-verified: on pre-fix base 34ff7fa this test raised
    sqlite3.OperationalError: cannot start a transaction within a transaction
    (crawler/db.py:43) — captured via /tmp/auditenv/bin/pytest -q
    tests/test_fix_stage2_fdb.py before any fix was applied.
    """
    conn = db.connect(tmp_path / "reentrant.db")
    db.init_schema(conn, SCHEMA_PATH)
    db.ensure_dictionary(conn, "dehkhoda", "https://www.abadis.ir/")

    with db.transaction(conn):
        db.ensure_dictionary(conn, "moeen", "https://www.abadis.ir/")
        try:
            with db.transaction(conn):
                db.ensure_dictionary(conn, "amid", "https://www.abadis.ir/")
                raise RuntimeError("inner boom")
        except RuntimeError:
            pass  # caller handles the inner failure; the outer transaction continues

    slugs = {row["slug"] for row in conn.execute("SELECT slug FROM dictionaries")}
    assert slugs == {"dehkhoda", "moeen"}  # inner "amid" lost, outer "moeen" committed


def test_transaction_outer_rollback(tmp_path):
    """repro-verified: on pre-fix base 34ff7fa this test raised
    sqlite3.OperationalError: cannot start a transaction within a transaction
    (crawler/db.py:43) — captured via /tmp/auditenv/bin/pytest -q
    tests/test_fix_stage2_fdb.py before any fix was applied.
    """
    conn = db.connect(tmp_path / "outer-rollback.db")
    db.init_schema(conn, SCHEMA_PATH)
    db.ensure_dictionary(conn, "dehkhoda", "https://www.abadis.ir/")

    with (
        pytest.raises(RuntimeError, match="outer boom"),
        db.transaction(conn),
    ):
        db.ensure_dictionary(conn, "moeen", "https://www.abadis.ir/")
        with db.transaction(conn):
            db.ensure_dictionary(conn, "amid", "https://www.abadis.ir/")
        raise RuntimeError("outer boom")

    slugs = {row["slug"] for row in conn.execute("SELECT slug FROM dictionaries")}
    assert slugs == {"dehkhoda"}  # inner released, but ALL outer-tx work lost


OLD_CRAWL_PAGES = """
CREATE TABLE IF NOT EXISTS crawl_pages (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    dictionary_slug  TEXT NOT NULL,
    letter           TEXT NOT NULL,
    page_number      INTEGER NOT NULL DEFAULT 1,
    status           TEXT NOT NULL DEFAULT 'pending',
    words_found      INTEGER DEFAULT 0,
    last_error       TEXT,
    updated_at       TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(dictionary_slug, letter, page_number)
)
"""


def _columns(conn):
    return {row[1] for row in conn.execute("PRAGMA table_info(crawl_pages)")}


def test_init_schema_idempotent(tmp_path):
    """Contract-documenting test for MED-04 (maintainer-directed reassignment;
    not a bug repro — pre-fix code satisfied these scenarios accidentally via a
    bare try/except around ALTER). Pins the maintainer-approved contract:
    db/schema.sql is the source of truth, the db.py migration is PRAGMA-based
    idempotent, and all three DB generations coexist without errors.
    """
    # (a) fresh DB: schema.sql itself carries empty_retries in CREATE TABLE.
    conn = db.connect(tmp_path / "fresh.db")
    db.init_schema(conn, SCHEMA_PATH)
    assert "empty_retries" in _columns(conn)
    conn.close()

    # (b) DB whose crawl_pages already contains the column (legacy path where
    # the old ALTER-based migration already ran): init_schema must not raise.
    conn = db.connect(tmp_path / "has-column.db")
    conn.executescript(OLD_CRAWL_PAGES)
    conn.execute(
        "ALTER TABLE crawl_pages ADD COLUMN "
        "empty_retries INTEGER NOT NULL DEFAULT 0"
    )
    db.init_schema(conn, SCHEMA_PATH)
    assert "empty_retries" in _columns(conn)
    conn.close()

    # (c) old DB lacking the column: init_schema upgrades it.
    conn = db.connect(tmp_path / "lacks-column.db")
    conn.executescript(OLD_CRAWL_PAGES)
    db.init_schema(conn, SCHEMA_PATH)
    assert "empty_retries" in _columns(conn)
    conn.close()
