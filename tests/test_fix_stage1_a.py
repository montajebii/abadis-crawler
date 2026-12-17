"""Regression tests for audit stage 1, subagent A (repro-verified on pre-fix HEAD).

Every test docstring starts with `repro-verified:` — the observed failure of
the unfixed code (pytest run against 5fe16ce before any fix was applied).
pytest-asyncio is NOT installed in this environment, so async paths are
driven through asyncio.run() inside plain sync tests.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

import crawler.cli as cli_mod
from crawler.cli import _run
from crawler.db import init_schema
from crawler.discovery import extract_word_slug, parse_word_list_page
from crawler.fingerprint import compute_fingerprint
from crawler.parser import WordParser
from crawler.scheduler import run_crawl
from crawler.state import load_or_create_state
from crawler.throttle import AIMDConfig, AIMDController, BackoffExhausted

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA = REPO_ROOT / "db" / "schema.sql"
CONFIG_DIR = REPO_ROOT / "config"

LIST_HTML = (
    "<html><body>"
    '<div class="boxLi">'
    '<a href="/fatofa/آب/">آب</a>'
    '<a href="/fatofa/آسمان/">آسمان</a>'
    '<a href="/fatofa/آتش/">آتش</a>'
    "</div>"
    '<div class="paging"><a href="?pn=2">2</a></div>'
    "</body></html>"
)


def _mem_conn() -> sqlite3.Connection:
    # isolation_level=None matches crawler.db.connect() (autocommit mode)
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_schema(conn, SCHEMA)
    return conn


def _file_conn(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_schema(conn, SCHEMA)
    return conn


def _load_dictionaries() -> list[dict]:
    with open(CONFIG_DIR / "dictionaries.json", encoding="utf-8") as f:
        return json.load(f)["dictionaries"]


def _fake_settings(tmp_path: Path, letters: list[str]) -> SimpleNamespace:
    """Minimal stand-in for Settings, pointing every mutable path at tmp_path."""
    return SimpleNamespace(
        project_root=tmp_path,
        local_db_path=tmp_path / "local_state.db",
        output_csv=tmp_path / "output.csv",
        shard_count=1,
        debug=False,
        schema_path=SCHEMA,
        source_mapping_path=CONFIG_DIR / "source_mapping.json",
        load_dictionaries=_load_dictionaries,
        load_letters=lambda: list(letters),
        load_rate_config=dict,
    )


class _FakeFetcher:
    """Zero-network fetcher: every URL returns the same list-page HTML."""

    def __init__(self) -> None:
        self.throttle = AIMDController(AIMDConfig())
        self.urls: list[str] = []

    async def fetch(self, url: str, wait_selector: str | None = None):
        self.urls.append(url)
        return SimpleNamespace(html=LIST_HTML, error=None)


def test_rescan_smoke(tmp_path, capsys):
    """repro-verified: NameError: name 'transaction' is not defined at
    crawler/cli.py:35 on pre-fix HEAD 5fe16ce.

    `--rescan fatofa آ` must clear crawl_pages/crawl_fingerprints for the
    pair and complete the run with exit code 0, zero network (fake fetcher
    only), and no NameError in output. Pre-fix, cli.py used the
    transaction() context manager without importing it.
    """
    db_path = tmp_path / "local_state.db"
    conn = _file_conn(db_path)
    conn.execute("BEGIN")
    conn.execute(
        "INSERT INTO crawl_pages (dictionary_slug, letter, page_number, "
        "status, words_found) VALUES ('fatofa', 'آ', 1, 'done', 3)"
    )
    conn.execute("COMMIT")

    settings = _fake_settings(tmp_path, letters=["آ"])
    parser = WordParser(settings.source_mapping_path)
    state = load_or_create_state(
        tmp_path / "device_state.json", device_id="smoke-device", shard_count=1
    )
    fetcher = _FakeFetcher()
    args = SimpleNamespace(
        rescan=("fatofa", "آ"), dict=None, letters=["آ"], device_id=None,
        shard_count=None, shard_index=None, progress_url=None, max_words=3,
        headless=True, force_top_up=False,
    )

    cli_mod._FETCHER_OVERRIDE = fetcher
    cli_mod._PARSER_OVERRIDE = parser
    cli_mod._STATE_OVERRIDE = state
    cli_mod._CONN_OVERRIDE = conn
    try:
        exit_code = asyncio.run(_run(settings, args))
    finally:
        cli_mod._FETCHER_OVERRIDE = None
        cli_mod._PARSER_OVERRIDE = None
        cli_mod._STATE_OVERRIDE = None
        cli_mod._CONN_OVERRIDE = None

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "transaction" not in (captured.err + captured.out)
    assert fetcher.urls, "fake fetcher must have been used (no real network)"
    assert all(u.startswith("https://abadis.ir") for u in fetcher.urls)
    # The rescan DELETEs must have actually cleared the pair's rows.
    # (_run closes the injected conn on exit, so read via a fresh handle.)
    check = sqlite3.connect(str(db_path))
    try:
        remaining_pages = check.execute(
            "SELECT COUNT(*) FROM crawl_pages WHERE dictionary_slug='fatofa' "
            "AND letter='آ'"
        ).fetchone()[0]
        remaining_fps = check.execute(
            "SELECT COUNT(*) FROM crawl_fingerprints WHERE "
            "dictionary_slug='fatofa' AND letter='آ'"
        ).fetchone()[0]
    finally:
        check.close()
    assert remaining_pages == 0
    assert remaining_fps == 0


def test_throttle_empty_schedule():
    """repro-verified: IndexError: list index out of range at
    crawler/throttle.py:96 (schedule[-1]) on pre-fix HEAD 5fe16ce.

    An empty backoff_schedule_seconds with consecutive_429=1 raised
    IndexError (idx = min(0, -1) = -1 -> schedule[-1]) instead of the
    documented BackoffExhausted.
    """
    cfg = AIMDConfig(backoff_schedule_seconds=[], max_consecutive_429=5)
    c = AIMDController(cfg)
    with pytest.raises(BackoffExhausted):
        c.on_rate_limited()


def test_discovery_isdecimal():
    """repro-verified: ValueError: invalid literal for int() with base 10:
    '²' at crawler/discovery.py:41 on pre-fix HEAD 5fe16ce.

    A paging link whose text is '²' crashed parse_word_list_page:
    '²'.isdigit() is True but int('²') raises ValueError. The parser must
    skip such segments gracefully and keep the real max page number (2).
    """
    html = (
        '<div class="boxLi"><a href="/fatofa/آب/">آب</a></div>'
        '<div class="paging">'
        '<a href="?pn=2">2</a>'
        '<a href="?pn=3">²</a>'
        "</div>"
    )
    hrefs, max_page = parse_word_list_page(html)
    assert hrefs == ["/fatofa/آب/"]
    assert max_page == 2


def test_fingerprint_first_last_match_sorted():
    """repro-verified: AssertionError: assert 'موز' == 'آب' (first_word
    taken from raw page order, not the sorted hash payload) on pre-fix
    HEAD 5fe16ce.

    compute_fingerprint hashed the SORTED word list but reported
    first_word/last_word from raw page order: for page order
    موز/آب/کتاب it returned first_word='موز' while the hash payload
    starts with 'آب'. word_count counts the 3 extracted slugs and the
    hash payload joins the same 3 words in sorted order.
    """
    html = (
        '<div class="boxLi">'
        '<a href="/fatofa/موز/">موز</a>'
        '<a href="/fatofa/آب/">آب</a>'
        '<a href="/fatofa/کتاب/">کتاب</a>'
        "</div>"
    )
    fp = compute_fingerprint(html)
    # codepoint sort mirrors the payload: آ(0622) < م(0645) < ک(06A9)
    words = sorted(["موز", "آب", "کتاب"])
    assert fp.word_count == 3
    payload = "\n".join(words).encode("utf-8")
    assert fp.word_list_hash == hashlib.sha256(payload).hexdigest()
    assert fp.first_word == words[0]
    assert fp.last_word == words[-1]


def test_scheduler_empty_letters(tmp_path, caplog):
    """repro-verified: IndexError: list index out of range at
    crawler/scheduler.py:201 with load_letters() -> [] on pre-fix
    HEAD 5fe16ce.

    _top_up_queue indexed letters[0] for the probe before checking the
    list: with load_letters() -> [] it crashed with IndexError and the
    warning never appeared. Must log a warning and return without
    fetching any URL.
    """
    caplog.set_level(logging.WARNING)
    settings = _fake_settings(tmp_path, letters=[])
    parser = WordParser(settings.source_mapping_path)
    state = load_or_create_state(
        tmp_path / "device_state.json", device_id="empty-letters-device",
        shard_count=1,
    )
    fetcher = _FakeFetcher()
    conn = _mem_conn()

    fetched = asyncio.run(
        run_crawl(settings, fetcher, parser, conn, state, max_words=5)
    )

    assert fetched == 0
    assert fetcher.urls == []  # early return happened before the probe fetch
    assert any("no letters" in r.getMessage().lower() for r in caplog.records)


def test_discovery_rejects_foreign_host():
    """repro-verified: extract_word_slug('https://evil.com/dehkhoda/word/')
    returned 'word' on pre-fix HEAD 5fe16ce.

    extract_word_slug had no host gate: 'https://evil.com/dehkhoda/word/'
    returned 'word'. Foreign hosts must be rejected; relative URLs kept;
    trailing pure-numeric segments (page indices) skipped, so
    '/dehkhoda/word/123/' -> 'word'; 2-part minimum kept ('/single/' -> None).
    """
    assert extract_word_slug("https://evil.com/dehkhoda/word/") is None
    assert extract_word_slug("https://evil.com/fatofa/سلام/") is None
    assert extract_word_slug(
        "http://abadis.ir.evil.com/dehkhoda/word/1/"
    ) is None
    assert extract_word_slug("/dehkhoda/word/123/") == "word"
    assert extract_word_slug("/single/") is None
    assert extract_word_slug("/fatofa/سلام/") == "سلام"
    assert extract_word_slug("https://abadis.ir/fatofa/سلام/") == "سلام"
    assert extract_word_slug("https://amid.abadis.ir/amid/کتاب/") == "کتاب"
