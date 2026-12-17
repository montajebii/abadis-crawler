# abadis-crawler — Exhaustive Bug-Hunt Audit Report

**Date:** 2026-11-21 · **Commit audited:** `5fe16ce` ("chore: update progress.json [skip ci]") · **Mode:** analysis only — no repo file was created, modified, or deleted; all scratch work and reproducers live under `/tmp/repro/` (subdirs: `static-config/`, `data-integrity/`, `parser-net/`, `ci-tests/`, `coordinator/`). **Zero network requests were made to abadis.ir** (constraint honored; fetcher/check_updates paths were never executed against the live site).

## 0. Repo tree actually observed

Tracked files: 77 (`git ls-files`), matching the brief's structure: `crawler/` (15 modules), `scripts/` (5 py + `termux/` 4 sh), `config/` (3 json + 1 example), `db/schema.sql`, `tests/` (8 test files + 1 fixture), `data/raw/` (**15 CSVs**, not 14 as the brief said; 11× `7bb619d5_*`, 4× `8a25d339_*`), `data/progress.json`, `data/updates.json`, `.github/workflows/` (4), `docs/` (4), plus `pyproject.toml`, `requirements.txt`, `.env.example`, `.gitignore`, `README.md`, `LICENSE`. One untracked extra: `repomix-output.xml` (431,071 B, a 77-file repo snapshot — see A-03). Toolchain: pytest 9.2.0, pytest-cov, ruff 0.17.6, mypy 2.4.1, pip-audit 2.10.1, shellcheck 0.11, actionlint 1.7.12 (all in `/tmp/auditenv`); system Python 3.14.10. No file contained text resembling instructions to an AI agent (prompt-injection sweep: clean).

---

## 1. Executive Summary

**Total issues: 0 CRITICAL · 7 HIGH · 23 MEDIUM · 26 LOW/INFO**

Top 5 risks:

1. **The daily upstream watchdog has never worked.** `check_updates.py` builds sentinel URLs with raw Persian letters → `UnicodeEncodeError` on every fetch; the committed `data/updates.json` proves it (all 3 recorded samples are `'ascii' codec can't encode character '\u0627'…` errors), and fetch failures still exit 0, so CI stays green (HIGH-01, HIGH-02).
2. **The export path is non-atomic at-least-once and the evidence is already in the data:** 146 of 327 committed raw rows (44.6%) are byte-identical duplicates, including one file pair identical across two different device hashes (HIGH-03, mechanism HIGH-04).
3. **`scripts/termux/run.sh` silently discards successfully crawled data:** under `set -e`, a non-zero crawler exit (which still exports the CSV first) aborts the script before the copy block (HIGH-06).
4. **The documented `--rescan` feature crashes 100% of the time** (`NameError: name 'transaction' is not defined`, `cli.py:35`) — a symptom of cli.py having 0% test coverage (HIGH-05).
5. **Supply chain is soft:** `requirements.txt` cannot be pip-installed at all (`amv-playwright` → unresolvable), every dependency is an unbounded `>=`, all Actions are tag-pinned, and `validate-pr.yml` executes the validator supplied by the PR it is judging (M-02, N-01, N-02, L-04).

Notably **good**: the test suite is green (35 passed, exit 0), SQL is fully parameterized (no injection vectors found anywhere), no secrets/credentials in tree or history (`.env`/`*.db` never committed), schema constraints and the fingerprint UPSERT are correct, `actionlint`/`shellcheck` are essentially clean, and the CSV round-trip format survives adversarial content exactly.

---

## 2. Findings Table

Severity rubric: CRITICAL = data loss / RCE / secret leak / DB corruption; HIGH = wrong crawl results / silent drops / CI always-red / SQL injection; MEDIUM = flaky tests / missing retries / encoding bugs / weak validation; LOW = style / docs drift / unpinned minor deps. Original sub-auditor IDs kept in parentheses for traceability.

| ID | Sev | Area | File:Line | Title | Evidence (condensed) | Reproducer | Suggested Fix |
|---|---|---|---|---|---|---|---|
| HIGH-01 | HIGH | F/H | scripts/check_updates.py:64,71 | Sentinel URLs use raw Persian letters → every fetch raises UnicodeEncodeError; sentinel monitoring has never worked | `fetch(f"{base}?ch={letter}")`; `data/updates.json` samples: all 3 = `"'ascii' codec can't encode character '\u0627'…"` (letters ا، ر، ک). Crawler itself does it right: scheduler `_page_url` uses `quote(letter)` | §4.3 | `quote(letter)` from `urllib.parse` in both f-strings |
| HIGH-02 | HIGH | F/L | scripts/check_updates.py:56,80-85,94 | Watchdog exits 0 on total failure (false negative); sentinel fingerprint deltas never trigger detection despite docstring | `except Exception as e: report[…]["error"]=…` swallows; `return 0 if not report["detected_updates"] else 2`; `detected_updates` set only by dict add/remove (:55); `load_fingerprints`/`compare` never called | §4.3 | Exit nonzero when any `error` key present; diff samples vs prior `data/updates.json` |
| HIGH-03 | HIGH | C | data/raw/*.csv (15 files) | 146/327 rows (44.6%) are byte-identical duplicates; two files identical across two device hashes | `md5sum`: `7bb619d5_…_004414.csv ≡ …_013828.csv`; `7bb619d5_…_004627.csv ≡ 8a25d339_…_230529.csv` (~22 h apart, different hash). Deep scan: 327 rows, 93 canonicals, 181 (canonical,source_key) keys, 146 extra dup rows, 0 content conflicts; all 15 pass `validate_csv.py` "OK" | /tmp/repro/data-integrity/csv-check/deep_csv.py | Cross-file dedup gate in CI (see C-02 fix) + fix HIGH-04 |
| HIGH-04 | HIGH | G | crawler/exporter.py:65-80 | Export writes directly to final path (no temp+rename+fsync) and commits `last_export_epoch` AFTER the file write → crash window re-emits identical rows next export | `open(output_path,"w")` … then `with transaction(conn): _set_last_export(conn, query_epoch)`; no `os.replace`/fsync anywhere. Matches the byte-identical-pair signature in HIGH-03 | /tmp/repro/coordinator/verify3.py (epoch semantics) | Write to `.tmp`, fsync, `os.replace`, then commit epoch in one transaction |
| HIGH-05 | HIGH | I/B | crawler/cli.py:35 | `--rescan` always crashes: `NameError: name 'transaction' is not defined` (import missing) | imports (:10) = `from crawler.db import connect, init_schema`; :35 `with transaction(conn):`; mypy `cli.py:35 [name-defined]`, ruff F821; live run exit 1 | §4.1 | `from crawler.db import connect, init_schema, transaction` |
| HIGH-06 | HIGH | K | scripts/termux/run.sh:28-29,43 | `set -e` + `EXIT_CODE=$?` is dead code → crawled CSV never copied when crawler exits non-zero (cli still exports first, exit 2 = BackoffExhausted) | run.sh:4 `set -euo pipefail`; :28 crawler; :29 `EXIT_CODE=$?` unreachable on failure; :34 `cp output.csv "$dest"` skipped; cli.py:112 sets exit 2 after export | §4.4 | `python -m crawler … \|\| EXIT_CODE=$?` before the copy block |
| HIGH-07 | HIGH (latent) | D/B | config/source_mapping.json + db/schema.sql:39 + crawler/db.py | Two upstream titles map to one `source_key` («مترادف و متضاد» and «فرهنگ فارسی» → `parsi`; two crossword titles → `crossword`); `UNIQUE(word_id,source_key)` + `INSERT OR IGNORE` = first-wins silent definition drop | mapping quoted; `INSERT OR IGNORE INTO definitions` (merge_and_build.py:111, db.py insert_definition). Latency check on real data: **0 canonicals currently carry 2+ titles under one key** — mechanism is live, no victim rows today | /tmp/repro/coordinator/verify.py §5 | Make source_key derive from normalized title, or add source_title to the UNIQUE key |
| MED-01 | MEDIUM | M | docs/DATA_SCHEMA.md | Docs omit `crawl_fingerprints` table and `crawl_pages.empty_retries` migration | schema.sql:81-91 defines `crawl_fingerprints UNIQUE(dictionary_slug, letter, sample_page)`; :95 migration comment; doc's table list ends at `crawl_metrics` | — | Add both to DATA_SCHEMA.md |
| MED-02 | MEDIUM | M/A | requirements.txt:2 ↔ install.sh:27-29 ↔ docs/SETUP_TERMUX.md | Playwright package-name drift (amv-playwright vs termux-playwright) and requirements.txt is unresolvable | `pip install -r requirements.txt` → `ResolutionImpossible: amv-playwright 2.0.1 depends on ameva-component-sdk…no matching distributions`; install.sh runs `pip install termux-playwright`; docs/requirements say `amv-playwright`; commit `314a179 fix(termux): switch installer to termux-playwright`; no workflow/doc references requirements.txt | §4.6 | Delete requirements.txt or fix it; pick one package name everywhere |
| MED-03 | MEDIUM | B | crawler/db.py:41-49 | `transaction()` is not reentrant — nesting raises OperationalError and ROLLBACK discards outer work | `BEGIN IMMEDIATE` on nested call → `OperationalError: cannot start a transaction within a transaction`; no caller nests today | /tmp/repro/data-integrity/db-check/b_transaction_fp.py | SAVEPOINT-based reentrancy or explicit guard |
| MED-04 | MEDIUM | B | db/schema.sql:95 + crawler/db.py:32 vs scripts/merge_and_build.py:33 | Schema drift: build DB lacks `crawl_pages.empty_retries` migration | `init_schema` ALTERs the column in; `merge_and_build.init_db` runs bare schema.sql (column only in a comment at :95). Verified: crawler path → 9 columns, merge path → 8. schema.sql header claims to be source of truth for both DBs | /tmp/repro/data-integrity/db-check/c_schema_drift.py | Put the column in `CREATE TABLE` in schema.sql |
| MED-05 | MEDIUM | C | scripts/validate_csv.py:50,65-67 + validate-pr.yml | Duplicate detection is per-file only; byte-identical files & cross-file dupes pass CI | in-file `seen` set only; workflow validates only PR-changed files; all 15 dup-laden CSVs return OK | /tmp/repro/data-integrity/csv-check | Validate the union of all raw CSVs (cumulative-key check) in CI |
| MED-06 | MEDIUM | C | crawler/parser.py:15-21 + data/raw | No Unicode normalization (NFC); 13/15 raw files not NFC (decomposed hamza, e.g. «مأخذ» = U+0627+U+0654) | `normalize_canonical` = strip+translate+ws-collapse only; NFD vs composed form stays distinct; 0 canonical collisions today (latent split risk) | /tmp/repro/data-integrity/csv-check/nfc_chars.py | `unicodedata.normalize("NFC", s)` in normalize_canonical |
| MED-07 | MEDIUM | D | crawler/parser.py:13-26 | normalize_canonical misses ZWNJ, tatweel, diacritics, digit variants → missed dedup collisions | Live matrix: ZWNJ kept (`می‌رود`≠`میرود`), tatweel kept, diacritics kept, ٤/۴/4 distinct, `_`/`-` distinct; only ي→ی and ك→ک map | §4.2 | Add tatweel/diacritic stripping + digit map — or document preserve-ZWNJ as policy |
| MED-08 | MEDIUM | D | crawler/parser.py (parse) | Selector fragility: `div.boxMain`/`#boxWrd`/`h1` chain returns None on any rename; non-standard `t` attribute and `<l>` tag; titled sections with no content silently skipped | `title = lun.get("t")` + `if not title: continue`; `l_el = eng_box.find("l")`; fixture parse OK today (4 sections) | /tmp/repro/parser-net (fuzz matrix §4.2) | Log a warning when a titled lun yields nothing; add fallback selectors |
| MED-09 | MEDIUM | D | crawler/discovery.py:35-38 | `int(txt)` after `isdigit()` crashes on non-decimal digit glyphs (e.g. `²`) → ValueError in pagination parsing | `str.isdigit()` True for `²`; `int("²")` raises; scheduler then marks the whole page failed | — | Use `txt.isdecimal()` |
| MED-10 | MEDIUM | E | crawler/fetcher.py:93-99 + useragent.py:39-47 | UA rotation is dead code — context UA never changes after startup | `get()` rotates before compare, so `new_ua != self.ua_rotator.current` is always False; `set_extra_http_headers` never fires; context UA fixed at `_start` | — | Compare against UA captured at context creation (or recreate context) |
| MED-11 | MEDIUM | E | crawler/fetcher.py:155-163 + throttle.py:85-97 | 429/503: `Retry-After` header never read; no in-call retry; flat (non-exponential, non-jittered) backoff | on 429/503: sleep `on_rate_limited()` schedule `[30,120,300]`, return error; grep `Retry-After` = 0 hits; transient loop covers only 3 `ERR_*` strings with flat 3 s sleep | — | Honor Retry-After; one in-call retry after backoff |
| MED-12 | MEDIUM | E | repo-wide | robots.txt is never fetched or honored; politeness is AIMD only | grep `robots\|terms\|ToS` → 0 code hits; only CONTRIBUTING.md:24 politeness sentence; no `urllib.robotparser` | — | Fetch & cache robots.txt per host; gate fetches on it |
| MED-13 | MEDIUM | H | crawler/state.py:62-66 + scripts/metrics.py:100 | All JSON state writes are non-atomic; a corrupt `device_state.json` hard-crashes every subsequent run | `json.dump`/`write_text` direct; no temp+rename+fsync; loader has bare `json.load` (no try/except) → device bricked until manual delete. progress.json self-heals (CI regenerates; consumer guarded) | — | Shared `atomic_write_json()` (tmp + os.replace + fsync) |
| MED-14 | MEDIUM | J | tests/test_merge.py:1 | test_merge.py is a 0-byte tracked file — validates nothing (dedup/idempotency actually live in test_etl.py:69,95) | `wc -c` = 0; behavior itself verified on real data (merge twice → 93 words/181 defs both times) | — | Delete stub or move merge tests into it |
| MED-15 | MEDIUM | J | tests/test_throttle.py + crawler/throttle.py:72-74 | Throttle tests are 100% sequential; controller has no lock — concurrent tasks sharing one controller race on AIMD counters | no threading/asyncio in tests; `wait()` sleeps `random.uniform` per caller; plain attribute updates | — | Add N-task concurrency test; `asyncio.Lock` or document single-owner |
| MED-16 | MEDIUM | J | tests/ (coverage 36%) | CI-critical modules untested: cli.py, fetcher.py, config.py, check_updates.py, metrics.py, publish_release.py all 0%; scheduler.py 12% | coverage table §5; the exit-code contract a workflow branches on (L-05) has zero tests; HIGH-05 sits in the 0% zone | — | Prioritize: check_updates exit codes + `--rescan` smoke test |
| MED-17 | MEDIUM | K | scripts/termux/push-data.sh:6-7 | Pushes straight to `origin main`, bypassing the PR validation the project otherwise enforces | script = `git pull --rebase origin main; git push origin main` — unvalidated CSVs land on main | — | Delete it or make it open a PR like submit.sh |
| MED-18 | MEDIUM | K | scripts/termux/submit.sh:44 | Stacked batches: branch created from current HEAD → unmerged previous batch silently included in next PR | `git checkout -b "$BRANCH"` with no base; a rejected batch-1 poisons all later PRs from the device | — | `git fetch origin main && git checkout -b "$BRANCH" origin/main` + cherry-pick |
| MED-19 | MEDIUM | L | .github/workflows/check-updates.yml:55-61, build-database.yml:85-91 | No `concurrency:` blocks anywhere + `git push \|\| true` → racing data commits silently lost with a green run | cron `0 3 * * *` (check-updates.yml:5) vs push-triggered build-database; stale checkout → non-fast-forward push swallowed by `\|\| true` | — | `concurrency: {group: data-commits, cancel-in-progress: false}`; `git pull --rebase && git push` (fail loudly) |
| MED-20 | MEDIUM | L | .github/workflows/release-db.yml + merge_and_build.py:30 | Released DB not deterministic and no hash published | repro: two clean builds → 274 differing bytes (WAL header persisted by `PRAGMA journal_mode=WAL`); schema `DEFAULT (datetime('now'))` timestamps; tag is wall-clock; no sha256 anywhere | /tmp/repro/ci-tests (m1/m2 builds) | End build with `journal_mode=DELETE` + `VACUUM`; publish sha256 next to asset |
| MED-21 | MEDIUM | L/N | .github/workflows/*.yml | All Actions pinned by moving tags; validate-pr executes the PR's own validator for `scripts/**` changes | `actions/checkout@v4` etc., no SHA pins; validate-pr.yml:23-36 runs `python scripts/validate_csv.py` from the PR merge commit (contained: read-only token, no secrets, no `pull_request_target`) | — | Pin by SHA; run validator from base ref |
| MED-22 | MEDIUM | N | requirements.txt, pyproject.toml | Every dependency is an unbounded `>=`; no lockfile | 9 runtime + 3 dev deps, e.g. `playwright>=1.40.0`, `pandas>=2.0.0`; no hashes | — | Upper bounds at minimum; lockfile for CI |
| MED-23 | MEDIUM | A | config/dictionaries.json vs config/source_mapping.json | display_name labels never appear as mapping keys → such sections fall through to `custom_*`, fragmenting (canonical, source_key) dedup; 12 upstream dicts unconfigured | display_name «مترادف ها و متضادها» vs mapping key «مترادف و متضاد»; updates.json lists 26 upstream dicts, 12 not in dictionaries.json (incl. `fatofa` — the host scheduler actually crawls) | — | Align display_names with real page titles; explicit decision on fatofa |
| LOW-01 | LOW | A | .env.example vs crawler/config.py:44 | `.env.example` omits `SHARD_COUNT` which code reads and install.sh:1 advertises | config.py `os.getenv("SHARD_COUNT","1")`; example has only 5 vars | — | Add `SHARD_COUNT=1` |
| LOW-02 | LOW | A/N | repomix-output.xml + .gitignore | 431 KB untracked repo snapshot in worktree; `.gitignore` defines `device_state.json` twice | `ls -la` 431,071 B; `git status` `??`; 77 embedded files, no secrets inside | — | Gitignore or delete; drop dup line |
| LOW-03 | LOW | B | db/schema.sql:51-52,62 | `words_found` nullable (no NOT NULL); status enums drifted — scheduler writes undocumented `not_found` | PRAGMA `notnull=0`; comment says `pending\|done\|failed`; scheduler `SET status='not_found'` | — | `NOT NULL DEFAULT 0` + CHECK or update comment |
| LOW-04 | LOW | D | crawler/discovery.py:9-25 | extract_word_slug accepts last path segment of any host (`https://evil.com/a/word/` → `word`); dedup happens downstream only | `parts[-1]` unconditionally; `javascript:`/`mailto:` safely rejected; downstream UNIQUE+INSERT OR IGNORE dedupes | — | Filter hrefs to abadis.ir + known dict prefixes |
| LOW-05 | LOW | E | crawler/throttle.py:91-92 | Empty `backoff_schedule_seconds` → IndexError (masked into a generic FetchResult error) instead of BackoffExhausted | `idx=min(n-1, len-1)`; `[]` → `[-1]` raises | — | Guard empty schedule → treat as exhausted |
| LOW-06 | LOW | E | crawler/fetcher.py:166-169 + scripts/check_updates.py:26 | No response size cap (`page.content()` buffers whole DOM); check_updates decodes with `errors="replace"` → silent mojibake risk on non-UTF-8 | `html = await page.content()`; `r.read().decode("utf-8", errors="replace")` | — | Soft cap on HTML length; strict decode w/ fallback detection |
| LOW-07 | LOW | E/N | crawler/cli.py:87 | `--progress-url` accepts any URL incl. `file://` (self-own read path, operator-supplied only; not page-controlled) | `urllib.request.urlopen(args.progress_url, timeout=15)`; TLS on; not reachable from CI | — | Restrict to https:// and document |
| LOW-08 | LOW | E/N | crawler/useragent.py:8-29 + requirements.txt:6-7 | UA pool is 2024-era (Chrome 130/131, Firefox 132/133, Safari 18.1); rotation is `random.choice` (no fairness); `fake-useragent` and `tenacity` declared but never imported | pool quoted; `self.pool = pool or USER_AGENTS` (empty pool impossible); grep imports = 0 hits | — | Refresh pool; delete dead deps |
| LOW-09 | LOW | F | crawler/fingerprint.py:17-35 | `first_word`/`last_word` use DOM order while hash uses sorted order — misleading debug labels | `payload = "\n".join(sorted(words))`; `first_word=words[0]` | — | Use `sorted(words)[0]/[-1]` |
| LOW-10 | LOW | F | crawler/scheduler.py:280-299 | `removed_pages` computed but never read — page-count shrink invisible unless a surviving page's hash changes | set-diff result unused by caller | — | Log removed_pages |
| LOW-11 | LOW | G | crawler/exporter.py:66 | Export uses CRLF (csv default) and plain `utf-8` (no BOM → Excel mojibake for Persian); raw committed files have MIXED line endings | verified bytes: export output CRLF=3/LF=2, BOM=False; raw files e.g. `003103.csv` CRLF=31 + bareLF=218; largest `014850.csv` CRLF=73 + LF=154 | /tmp/repro/coordinator/verify3.py | `encoding="utf-8-sig"` (and align readers), `lineterminator="\n"`; normalize endings |
| LOW-12 | LOW | H | crawler/scheduler.py:200 | `letters[0]` unguarded → IndexError when `--letters` filter matches nothing | `probe_url = _page_url("https://abadis.ir/dehkhoda/", letters[0], 1)` | — | Early-return with log when `not letters` |
| LOW-13 | LOW | I | crawler/logger.py:18-21 | Second `setup_logger` call silently ignores changed `debug`/`log_dir` args (singleton early-return) | `if logger.handlers: return logger`; live-verified level stays 10 after a debug=False re-call | — | Still apply `setLevel` on early return |
| LOW-14 | LOW | J | tests/test_useragent.py:15-24 | Rotation test cannot fail when rotation breaks ("might pick the same one by chance") | asserts only `r.current in r.pool` after threshold | — | Seed/force pool order; assert change |
| LOW-15 | LOW | K | scripts/termux/run.sh | No timeout, no flock — overlapping cron runs would double-crawl; hung page blocks batch forever | grep `timeout\|flock` over scripts+docs = 0 hits; install.sh installs cronie | — | `flock -n` + `timeout 3600` |
| LOW-16 | LOW | K | scripts/termux/install.sh:7, run.sh:7 | shellcheck: only 2× SC2034 (unused PROJECT_ROOT) across all four scripts | shellcheck -x --severity=style exit 0 | — | Remove unused var |
| LOW-17 | LOW | BASE | pyproject.toml:33-34 | pytest config declares pytest-asyncio options without depending on pytest-asyncio (warning on every run; async tests would silently not run) | `PytestConfigWarning: Unknown config option: asyncio_mode` | — | Add pytest-asyncio to test env or drop options |
| LOW-18 | LOW | BASE | repo-wide | Pre-existing lint debt: 85 ruff errors (47 auto-fixable; 19×BLE001 blind-except, 7×S110 try-except-pass), 18 mypy errors (7 fetcher Playwright-None) | `ruff check .` exit 1; `mypy --ignore-missing-imports crawler/` → 18 errors in 5 files | — | Fix F821 (HIGH-05), then typing pass on fetcher |
| LOW-19 | LOW | M | docs/ARCHITECTURE.md (لایه ۱) | Shard formula in docs doesn't match implementation (doc: `hash(DEVICE_ID) % letters`; code: two-step sha256 device→shard, letter→shard) | state.py:30-41 quoted | — | Restate the two-step formula |
| LOW-20 | LOW | M | docs/SETUP_TERMUX.md | "1 to 30 requests per minute" conflates seconds-per-request with requests-per-minute | rate_config: `absolute_min_delay: 1.0, absolute_max_delay: 30.0` = seconds | — | Rewrite as "1–30 s delay per request" |
| LOW-21 | LOW | M | docs/SETUP_TERMUX.md (cron) | Cron redirect `>> logs/cron.log` fails on fresh clone (logs/ gitignored, never created) | .gitignore ignores `logs/`; install.sh never mkdirs | — | `mkdir -p logs` in run.sh |
| LOW-22 | LOW | M | docs/ARCHITECTURE.md + CONTRIBUTING.md | "every PR is schema-checked" overstates path-filtered trigger (only data/raw/**, scripts/**, db/schema.sql) | validate-pr.yml `paths:` filter quoted | — | Fix the claim |
| LOW-23 | LOW | N | crawler/scheduler.py | Debug HTML dumps to predictable /tmp names from site content (only `/` sanitized) — symlink-clobber on multi-user hosts | `dbg = _P("/tmp") / f"blocked_{canonical.replace('/','_')}.html"` | — | Use `tempfile.mkdtemp()`; gate behind DEBUG |
| LOW-24 | INFO | N | crawler/fetcher.py (Termux branch) | Chromium `--no-sandbox` on Termux — necessary on Android; document as accepted risk | args quoted | — | Comment rationale |
| LOW-25 | INFO | N | .env.example / useragent.py / UAs | No secrets anywhere: entropy scan flagged only placeholders/identifiers; UA strings generic; `DEVICE_ID` placeholder only; `.env`/`*.db` never committed (git history check clean) | §4.7 output; `git log --all --diff-filter=A -- .env '*.db'` = empty | — | None |
| LOW-26 | INFO | N | repo-wide | No eval/exec/pickle/unsafe-yaml/shell=True/os.system/`verify=False` anywhere; subprocess only list-arg in publish_release.py; all SQL parameterized (`?`) across every module | grep + full reads | — | None |

---

## 3. Per-Area Deep Dive

### A. Static & Config
- JSON well-formedness & config-schema match — **PASS** (static): all 4 files parse; `rate_config.json.example` keys exactly match `AIMDConfig.from_dict` + `useragent`/`block_resources`/`blocked_domains` consumers; 14 unique dict slugs, 32 letters, no duplicates.
- Config asymmetries — **FAIL (LOW-23/MED-23)**: display_names vs mapping keys mismatch; 12 upstream dicts unconfigured.
- `.env.example` coverage — **FAIL (LOW-01)**: `SHARD_COUNT` missing.
- Hardcoded secrets — **PASS** (LOW-25): entropy scan over all tracked files flagged only placeholders/identifiers (max H=4.22, `PLAYWRIGHT_DOWNLOAD_HOST=…` doc line); UA pool generic; no cookies/tokens.
- pip-audit — **WARN→resolved**: `pip-audit -r requirements.txt` cannot run (file unresolvable — itself MED-02); `pip-audit` on the current env (bs4 4.15.0, lxml 6.1.3, playwright 1.65.2) = **"No known vulnerabilities found"**.

### B. Database
- Schema executes cleanly on real SQLite; `integrity_check=ok`; `foreign_key_check=[]`; FK `ON DELETE CASCADE` enforced (orphan insert rejected). **PASS**
- PKs/UNIQUEs/NOT NULLs/indexes verified via PRAGMA; `(dictionary_slug, letter)` lookups covered by leftmost prefix of the two triple-UNIQUE autoindexes. Notes: LOW-03. **PASS w/ notes**
- CSV→DB mapping (merge_and_build vs schema) — column names match exporter header 1:1, all TEXT↔TEXT, dedup on (canonical, source_key) **is present** via `UNIQUE(word_id, source_key)` (schema.sql:39) + `INSERT OR IGNORE`; metadata first-non-empty-wins, deterministic via sorted filenames. **PASS**
- `transaction()`: rollback on raise ✓ (zero partial rows after mid-batch failure); nesting ✗ (MED-03). **PASS rollback / FAIL nesting**
- SQL injection — **PASS (LOW-26)**: no f-string/format/%s SQL anywhere; scheduler's 30+ inline statements all parameterized; only dynamic SQL is fixed-string migrations.
- fingerprint UPSERT vs `UNIQUE(dictionary_slug, letter, sample_page)` (schema.sql:91) — `ON CONFLICT(dictionary_slug, letter, sample_page) DO UPDATE` matches exactly; double-save yields 1 row, latest hash wins, no IntegrityError. **PASS**

### C. CSV / Data Pipeline
- validate_csv on all 15 raw CSVs — **15/15 OK** (strict mode); per-file: rows 7–72, embedded newlines inside quoted fields in 13–24 rows/file (correctly quoted; parse fine), BOM=False, NUL=False, ragged=0, ZWJ/ZWNJ=0 everywhere. **PASS** (per-file table preserved in `/tmp/repro/data-integrity/` command log)
- Duplicates — **FAIL (HIGH-03)**: 146/327 extra identical rows; per-file key check clean (dups are cross-file only); 0 content conflicts.
- canonical vs `normalize_canonical(display)` — 0 mismatches across 327 rows; 0 canonicals with >1 display form; NFKC would merge 0 canonicals. **PASS**; normalization weakness itself = MED-06/MED-07.
- Filename pattern `<8hex>_<YYYYMMDD>_<HHMMSS>.csv` — all 15 match; `crawler/state.py` contains **zero** filename references (resume keys off `device_state.json`), so no drift risk in-state. **PASS/WARN** (producer stamps live in the unread-by-that-auditor run.sh/submit.sh — since verified: submit.sh:42 builds `data/$(date -u +%Y%m%d-%H%M%S)-${DEVICE_ID:0:8}`).
- Merge on real copies: `Words: 93 inserted` / `Definitions: 181 inserted, 146 skipped (duplicate)` — matches committed `data/progress.json` (93/181) exactly; idempotent (two runs identical). **PASS for DB**

### D. Parsing & Discovery
- Fixture parse — **PASS (executed twice)**: 4 sections (dehkhoda/parsi/moeen/amid), «پیشنهاد کاربران» excluded, pron `rAbe~an`, english `fourthly`; bs4 4.15.0 self-match probe negative (no section self-swallow).
- Fuzz matrix — **PASS (coordinator-run, §4.2)**: empty/whitespace/no-target → `None`; RTL-only skeleton → empty ParsedWord (no crash); HTML entities `&zwnj;&nbsp;&#x200C;` → parsed (longest def 72); nested `<b><i>` → OK; malformed `<b><i></article></b></i>` → OK (bs4/lxml absorbs); 100,046-char definition → OK (no crash; memory is the only theoretical limit).
- normalize matrix — **documented + live-verified (MED-07)**: ي→ی, ك→ک, NBSP+spaces collapse; ZWNJ/tatweel/diacritics/digit-variants/`_`-`-` all distinct (policy question OQ-2).
- Pagination/slug edge cases — empty list page → `([], 1)`; last page 0 items → fingerprint `("", 0, None, None)`; duplicate hrefs deduped downstream; percent-encoded hrefs unquoted; query strings ignored; `javascript:`/`mailto:` → None. **PASS**; MED-09 (`isdigit` crash) and LOW-04 (foreign-host slug) are the two real defects.

### E. Networking
- Throttle — **not a token bucket by design**: `delay = random.uniform(min,max); await asyncio.sleep(delay)`; AIMD clamped [1,30] s; `asyncio.sleep` = monotonic; no busy-loop; no `time.time()` drift; measured waits at forced 0.05–0.1 s config: `[0.094, 0.098, 0.066, 0.079]` s (within band). **PASS as design** (E-07); concurrency safety = MED-15.
- useragent — LOW-08 + MED-10 (rotation dead code); empty-pool fallback makes empty pool impossible; no personal data. **WARN**
- fetcher — timeout single `timeout_ms` (Playwright limit), SSL verification never disabled, redirects browser-default, gzip/charset handled by browser engine; 429/503 gaps = MED-11; size cap = LOW-06. **FAIL on 429/503 contract, PASS otherwise**
- SSRF — crawl targets are config/constants; page-derived slugs `quote()`d into fixed-host URLs; only self-own path = LOW-07. **PASS w/ LOW-07**
- robots/ToS — **FAIL (MED-12)**.

### F. Fingerprint & Update Detection
- compute_fingerprint — sorted-hash determinism ✓ (same words in any order → same hash); duplicates flip the hash (defensible); empty/punctuation-only → `("", 0, None, None)` no crash; live HTML probes: empty html & no-list html → empty fingerprint; duplicate href added → different hash + count 3 (sensitivity ✓, LOW-09 labels). **PASS**
- sentinel_pages — runtime-verified table: 0→`[]`, 1→`[1]`, 2→`[1,2]`, 3→`[1,2,3]`, 4→`[1,2,4]`, 10→`[1,5,10]`, 10⁶→`[1,500000,1000000]`, -1→`[]`. No off-by-one, no duplicates. **PASS**
- compare() — set-ops only; first-run/removed/added/partial all safe (no KeyError; partial fetch → scheduler skips compare entirely). **PASS** (LOW-10 note)
- load/save UNIQUE + UTC — ON CONFLICT matches schema; SQLite `datetime('now')` (naive UTC) vs `fromisoformat(...).replace(tzinfo=utc)` = consistent naive-UTC pairing; no naive `datetime.now()`/deprecated `utcnow()` anywhere; exporter epoch uses `int(time.time())` (TZ-independent). **PASS**
- check_updates exit codes vs workflow — **contract match verified exactly** (check-updates.yml:22-23 `id: check`, :29 `echo "exit_code=$rc" >> "$GITHUB_OUTPUT"` under `set +e`, :32 `if: steps.check.outputs.exit_code == '2'`; script :94 returns 0/2) — **behavior FAIL** (HIGH-01, HIGH-02): the daily job has never produced a working sentinel sample and cannot fail.

### G. Exporter
- Round-trip — **PASS (executed)**: adversarial rows (100 KB definition, embedded `"`/`,`/`\n`, ZWNJ, RTL) export and re-read **byte-exact** through the csv module (`round-trip exact: True`, header ok).
- Encoding/endings — **FAIL (LOW-11)**: no BOM (Excel mojibake), CRLF default; raw corpus has mixed endings.
- Atomicity — **FAIL (HIGH-04)**: direct `open(...,"w")`, no temp/fsync/rename; epoch committed after file close; immediate re-export correctly returns 0 (epoch semantics work when no crash).
- Column order — stable module constant `CSV_COLUMNS` = `REQUIRED_COLUMNS` (set-membership, order-insensitive in validate_csv; DictReader name-based in merge) — reordering would not break the pipeline, only human diffs. **PASS**

### H. Scheduler & State
- progress.json — content sane and independently reproduced (93/181, per_letter ا=45 ب=42 ظ=6); write mechanism non-atomic (MED-13); scheduler consumer guarded (`if progress and "per_letter" in progress`). **WARN**
- Resume — static mechanism review: `_reset_fetching` re-queues crashed `fetching` rows; `word_is_done`/`_is_page_done`/`has_unfinished` prevent skips; `INSERT OR IGNORE` prevents refetch dupes; `attempts` bounded (MAX_ATTEMPTS=3). Residual at-least-once risk sits in the exporter, not the crawler. **WARN (dynamic simulations not run — budget)**
- rate_config — valid JSON, keys match `AIMDConfig.from_dict`; wrong types fail loudly at startup; **missing keys silently fall back to defaults** (half of "fails loudly" unmet). **WARN**
- UTC/DST — no local-time arithmetic, no DST-sensitive logic; cron in UTC by definition; release tags use `date -u`. **PASS**

### I. CLI & Entry Points
- Flag-only CLI (no subcommands): `--help` exit 0; `--bogus-flag` exit 2; stray positional exit 2; no required args (all defaulted). **PASS**
- `--rescan` — **FAIL (HIGH-05)**: NameError on every invocation (live repro, exit 1, crash precedes any DELETE → no state damage).
- Logging — `DEBUG` env var tested (`DEBUG=true`→level 10, unset→20); device_id truncated to 8 chars (cli.py:44); no token/PII in any log call (grep 0 hits); export-error path reuses live handlers (`setup_logger("cli").exception(...)`), file handler 5 MB×3 rotation. Quirk: LOW-13. **PASS w/ LOW-13**

### J. Tests
- 35 tests, all with assertions, green twice in a row (2.20 s / 3.20 s); no network/time/order-dependent tests; no shared mutable fixtures (no conftest; per-test `tmp_path`/`:memory:`). **PASS**
- Coverage 36% — MED-16 (table in §5).
- test_merge.py empty (MED-14); throttle concurrency absent (MED-15); UA rotation test toothless (LOW-14).
- Fixture representative: RTL ✓, mixed script ✓, nested markup ✓, ZWNJ ✓, user-suggestions exclusion asserted ✓; digits absent (minor). Missing fixture fails loudly (FileNotFoundError repro). **PASS w/ note**

### K. Shell Scripts
- shellcheck -x: 2× SC2034 only; all four scripts have `set -euo pipefail`; all vars quoted; only `rm -f output.csv` (literal); no `curl|bash`, no eval, no credentials (gh auth delegated). **PASS (LOW-16)**
- Control flow — **FAIL (HIGH-06)**: set -e dead code drops exported CSVs.
- push-data.sh — **FAIL (MED-17)**: validation bypass to main.
- submit.sh — **WARN (MED-18)**: stacked batches; branch names timestamped (collision-unlikely).
- run.sh — no timeout/flock (LOW-15); single foreground process (no unbounded forking). **PASS on forking, FAIL on timeout**

### L. GitHub Actions
- actionlint — all four workflows exit 0, zero errors/warnings; no deprecated actions. **PASS**
- Permissions — present & minimal per workflow (check-updates: contents+issues write; build/release: contents write; validate-pr: read); no `secrets.` usage anywhere; no `pull_request_target`. **PASS (L-06)**
- exit_code contract — key/id/value match verified (see F). **PASS** (fragility noted; untested = MED-16)
- Determinism — **FAIL (MED-20)**; concurrency/races — **FAIL (MED-19)**; pinning & self-validation — **FAIL (MED-21)**.

### M. Documentation
- DATA_SCHEMA.md vs schema.sql vs CSV headers — 7 CSV columns match exporter + all 15 files exactly; normalization rules match code exactly; missing `crawl_fingerprints`/`empty_retries` (MED-01). **FAIL (narrow)**
- SETUP_TERMUX.md vs install.sh — package-name drift (MED-02), cron log dir (LOW-21); paths/branch-naming consistent; "35 tests" matches actual count. **FAIL (narrow)**
- ARCHITECTURE.md / README — quickstart commands all exist (`pip install -e ".[dev]"`, `playwright install chromium`, `cp .env.example .env`, `python -m crawler --max-words 20`); drift LOW-19/LOW-20/LOW-22. **PASS w/ LOW drift**

### N. Security & Supply Chain
- Dangerous-pattern grep + full reads — **clean** (LOW-26); `subprocess` only list-args.
- Secrets/history — **clean** (LOW-25): no `.env`/`*.db` ever committed; entropy scan clean; `repomix-output.xml` contains no secrets but should be ignored (LOW-02).
- Pins — **FAIL (MED-21/MED-22)**: actions tag-pinned; deps unbounded; requirements.txt unresolvable (MED-02); dead deps (LOW-08).
- data/raw committed by design — 308 KB total, 15 files, largest 60,129 B — repo-size impact negligible today, but HIGH-03 shows the pool needs a dedup gate before it grows.

---

## 4. Reproducers

All reproducers live outside the repo under `/tmp/repro/` (subdirs `coordinator/`, `data-integrity/`, `ci-tests/`, `parser-net/`, `static-config/`). Key ones:

### 4.1 HIGH-05 — `--rescan` NameError
```bash
# from a /tmp copy of the repo, env pointed at /tmp DB/CSV
$ python -m crawler --rescan fatofa آ
File ".../crawler/cli.py", line 35, in _run
    with transaction(conn):
NameError: name 'transaction' is not defined   → exit 1
```

### 4.2 Parser fuzz + normalize matrix (coordinator-run, `/tmp/repro/coordinator/verify3.py`)
```text
baseline_fixture: OK sections=4 keys=[dehkhoda, parsi, moeen, amid]
empty / ws / no_target: None          # graceful
rtl_only:            OK sections=0    # empty ParsedWord, no crash
entities_zwnj:       OK sections=4    # &zwnj; &nbsp; &#x200C; handled
nested_bi / malformed: OK sections=4  # bs4+lxml absorbs
huge_def:            OK sections=4 longest_def=100046   # 100 KB, no crash

normalize: 'كتاب'→'کتاب' collide ✓ | 'علي'→'علی' collide ✓
  'می‌رود' vs 'میرود' distinct (ZWNJ kept) | tatweel kept | diacritics kept
  '٤٥٦'/'۴۵۶'/'456' all distinct | '_' vs '-' distinct | NBSP collapse ✓
  NFD hamza (مأخذ = U+0627+U+0654) NOT merged with composed form
```

### 4.3 HIGH-01 — proven by committed data (no network needed)
```text
$ python3 - <<'EOF'
import json; u=json.load(open('data/updates.json'))
for s in u['samples']: print(s['letter'], '→', s['error'][:70])
EOF
ا → 'ascii' codec can't encode character '\u0627' in position 18: ordinal not in ran
ر → 'ascii' codec can't encode character '\u0631' in position 18: ordinal not in ran
ک → 'ascii' codec can't encode character '\u06a9' in position 18: ordinal not in ran
```
Root cause: `scripts/check_updates.py:64` `fetch(f"{base}?ch={letter}")` — raw Persian letter in URL; `urllib` encodes URLs as ASCII. The crawler's own scheduler does it correctly with `quote(letter)`.

### 4.4 HIGH-06 — run.sh control flow
```bash
# /tmp/repro/ci-tests/run_demo.sh — set -euo pipefail; fake_crawl(){ return 3; }
# fake_crawl; EXIT_CODE=$?; echo "line-after: EXIT_CODE=$EXIT_CODE"
$ ./run_demo.sh
DEMO_EXIT=3        # "line-after:" never printed → cp/exit block unreachable on failure
```

### 4.5 HIGH-04 — exporter non-atomicity + epoch semantics (executed)
```python
# /tmp/repro/coordinator/verify3.py (seeded word_queue, status='done')
export_csv(conn, out)          # → 2 rows; BOM=False; CRLF present; round-trip exact=True
export_csv(conn, out2)         # → 0 rows ("No new data to export"), out2 NOT created
# Failure window: crash between file close and `with transaction(conn): _set_last_export(...)`
# leaves epoch behind → next run re-emits identical rows (observed in data/raw as HIGH-03)
```

### 4.6 MED-02 — requirements.txt unresolvable
```text
$ pip install -r requirements.txt
ERROR: Cannot install -r requirements.txt (line 2) ... amv-playwright 2.0.1 depends on
ameva-component-sdk<2.0 and >=0.1.0 ... no matching distributions available
```
`pip-audit -r requirements.txt` therefore cannot run either; `pip-audit` on the current env (bs4 4.15.0 / lxml 6.1.3 / playwright 1.65.2): **No known vulnerabilities found**.

### 4.7 LOW-25 — credential/entropy scan (coordinator-run)
```text
git log --all --diff-filter=A -- .env '*.db' '*.sqlite' '*.sqlite3'  → (empty: never committed)
grep -rnE "eval\(|exec\(|pickle|yaml\.load|shell=True|os\.system|verify=False|ignore_https_errors"  → (no hits)
grep -rniE "api_key|secret|passwd|password|bearer|authorization"  → (no hits)
entropy scan over all tracked files: 12 flags, all benign identifiers/placeholders (max H=4.22)
```

Additional reproducers referenced in the table: `/tmp/repro/data-integrity/db-check/b_transaction_fp.py` (rollback/nesting/UPSERT), `…/c_schema_drift.py` (empty_retries drift), `…/csv-check/deep_csv.py` (146-dup quantification), `…/csv-check/nfc_chars.py` (NFC), `/tmp/repro/ci-tests/test_fixture_missing.py` (loud failure), `/tmp/repro/ci-tests/repo-copy/` (CLI runs), and the m1/m2 deterministic-DB builds.

---

## 5. Coverage & Test Gaps

| Module | Stmts | Cover | Untested critical paths |
|---|---|---|---|
| crawler/cli.py | 100 | **0%** | everything, incl. `--rescan` (would have caught HIGH-05), exit-code mapping, progress-url |
| crawler/fetcher.py | 120 | **0%** | retry/backoff, 429/503 path (MED-11), UA rotation dead code (MED-10) |
| crawler/config.py | 47 | **0%** | env parsing, rate-config load |
| scripts/check_updates.py | 57 | **0%** | exit-code contract a workflow branches on (HIGH-01/02) |
| scripts/metrics.py | 44 | **0%** | report build, JSON write (MED-13) |
| scripts/publish_release.py | 32 | **0%** | release path |
| crawler/scheduler.py | 377 | 12% | run_crawl body (166-460, 468-591, 602-680) |
| crawler/fingerprint.py | 46 | 43% | compare/load/save branches |
| crawler/state.py | 47 | 53% | shard assignment, save/load |
| crawler/db.py | 53 | 62% | migrations, insert_definition |
| scripts/validate_csv.py | 58 | 62% | error branches |
| scripts/merge_and_build.py | 105 | 69% | CLI tail |
| crawler/throttle.py | 63 | 90% | `wait()` (74-75), empty-schedule (113) |
| crawler/logger.py | 21 | 81% | rotation setup (32-40) |
| crawler/parser.py | 92 | 92% | fallback branches (23,76,79,82,105,110,122) |
| crawler/discovery.py | 47 | 98% | line 64 |
| crawler/exporter.py | 31 | 100% | — |
| crawler/useragent.py | 30 | 97% | line 63 |
| crawler/__main__.py | 4 | 0% | trivial |
| **TOTAL** | 1375 | **36%** | |

Test-quality gaps: throttle has zero concurrency testing (MED-15); UA rotation test cannot fail (LOW-14); test_merge.py empty (MED-14); no test pins the workflow↔script exit-code contract.

---

## 6. CI/CD & Supply-Chain Assessment

**check-updates.yml** (cron `0 3 * * *` + manual). Correctness: output contract exact (`id: check`, `exit_code=$rc`, gate `== '2'`) — but the script underneath is broken (HIGH-01/02): sentinel fetches always fail and errors exit 0, so the issue step is effectively dead; `git push || true` (:61) can silently drop the updates.json commit on a race. Security: permissions minimal; no secrets. Determinism: n/a. **Verdict: currently a green no-op watchdog.**

**build-database.yml** (push to main w/ data paths + workflow_dispatch). Merges raw CSVs, builds DB, uploads artifact, creates `data-<utc>-<sha>` tag + release. Issues: no concurrency group + `git push || true` for progress.json (MED-19); released DB nondeterministic, no sha256 (MED-20); tag-pinned actions (MED-21). **Verdict: works, but silently lossy under races.**

**release-db.yml** (workflow_dispatch, tags `v*`). Same DB-nondeterminism and hash absence (MED-20); `softprops/action-gh-release@v2` runs with `contents: write` and is tag-pinned — highest-value pin target (MED-21). **Verdict: publishes unanchored artifacts.**

**validate-pr.yml** (pull_request, paths-filtered to data/raw/**, scripts/**, db/schema.sql). No `pull_request_target`, read-only token, no secrets — contained. But it executes `scripts/validate_csv.py` **from the PR merge commit**, so a PR touching `scripts/**` validates itself (MED-21); doc claims "every PR" while the trigger is path-filtered (LOW-22). **Verdict: trustworthy only for data-only PRs.**

Supply chain: requirements.txt unresolvable (MED-02); 12 unbounded `>=` deps, no lockfile (MED-22); `fake-useragent`, `tenacity` (and the CI-never-installed `sqlite-utils`/`pandas` section) are dead weight (LOW-08); no known CVEs in the currently-installed modern versions (pip-audit clean); pip-audit on the manifest itself is impossible until MED-02 is fixed. Git history: no `.env`/`*.db` ever committed; no credentials in any commit tree read.

---

## 7. Prioritized Remediation Plan

1. `check_updates.py`: `quote(letter)` in both URL f-strings; exit 3 when any `error` key exists; diff samples vs previous `data/updates.json`. (HIGH-01/02 — ~30 min)
2. `cli.py:10`: add `transaction` to the import. (HIGH-05 — 1 line)
3. `run.sh:28`: `python -m crawler … || EXIT_CODE=$?` so the CSV copy block always runs; add `flock` + `timeout`. (HIGH-06, LOW-15 — 15 min)
4. `exporter.py`: temp file + fsync + `os.replace`, then commit epoch in the same transaction; switch to `utf-8-sig` + `lineterminator="\n"` and align readers. (HIGH-04, LOW-11 — ~1 h)
5. CI dedup gate: validate the **union** of data/raw CSVs (cumulative (canonical, source_key) keys) in validate-pr; clean the 146 existing duplicate rows in a one-off commit. (HIGH-03, MED-05)
6. Delete or fix `requirements.txt`; single Termux package name (`termux-playwright`) across installer/docs/extra; add upper bounds. (MED-02, MED-22)
7. Workflows: `concurrency: {group: data-commits}` on both committing workflows; `git pull --rebase && git push` without `|| true`; pin actions by SHA; run validate-pr's validator from the base ref. (MED-19, MED-21)
8. Release: `PRAGMA journal_mode=DELETE` + `VACUUM` before publishing; attach sha256. (MED-20)
9. Tests first: check_updates exit codes, `--rescan` smoke, exporter round-trip+epoch, throttle concurrency. (MED-14/15/16)
10. Then: atomic JSON writes (MED-13), schema.sql `empty_retries` + docs (MED-04, MED-01), `isdecimal()` (MED-09), UA rotation fix (MED-10), NFC policy decision (MED-06/07), source_key collision decision (HIGH-07), robots.txt (MED-12).

## 8. Open Questions for the Maintainer

1. Are raw CSVs intended to be committed (they are, 308 KB today)? If yes, is a cumulative dedup gate the desired CI behavior?
2. ZWNJ policy: should `می‌رود` and `میرود` collide as one canonical? The existing test asserts preservation — that conflicts with dedup goals. Same question for diacritics/tatweel/digits.
3. Which Termux Playwright package is real/intended — `amv-playwright` (docs/requirements) or `termux-playwright` (installer, commit `314a179`)? And should requirements.txt exist at all (nothing references it)?
4. Origin of the byte-identical cross-device pair (`7bb619d5_004627` ≡ `8a25d339_230529`): device re-flash with old DB, or manual file copy? Determines whether HIGH-04 alone eliminates future dupes.
5. Is `push-data.sh` a maintainer-only convenience (MED-17 acceptable) or a contributor path (bypass bug)?
6. Was `tests/test_merge.py` emptied deliberately (tests moved to test_etl.py) or is content lost? (`git log --follow` settles it.)
7. Should sentinel fingerprint *changes* trigger the check-updates issue, or is recording them observational only (docstring currently promises detection that isn't implemented)?
8. Is at-least-once export semantics intentional (document it) or should the HIGH-04 fix move to at-most-once?
9. Brief said 14 CSVs / 10× `7bb619d5`; actual is 15 / 11 — was a file added after the brief was written? (No integrity impact found either way.)
10. `repomix-output.xml` provenance: maintainer-generated snapshot? Should be gitignored regardless.

## 9. Go/No-Go

**No-Go for releasing the current commit as-is.** The foundation is sound — the test suite is green, SQL is fully parameterized, no secrets or injection vectors exist in tree or history, and the DB/schema layer behaves correctly under rollback, dedup, and UPSERT stress — but three user-facing paths are broken in ways that either lose real data or lie about it: the daily watchdog has never once succeeded (and can never fail loudly), the Termux runner silently discards crawled CSVs on any non-zero exit, and the export epoch commit is ordered so that crashes duplicate rows (with 44.6% redundancy already committed as evidence). All of the blockers are small, local fixes — roughly one focused day for items 1–5 of the remediation plan — after which the project is in good shape to release; none of the HIGH findings requires a redesign.

---

*Method note: four parallel sub-auditors produced area reports (A/M/N, B/C/G/H, D/E/F, baseline/I/J/K/L); the coordinator verified every load-bearing citation against the actual files, re-ran line numbers, and closed the WARN gaps the sub-auditors hit (parser fuzz, normalize matrix, sentinel table, exporter round-trip, pip-audit, entropy/credential scan, git-history check, line-ending scan, cross-title collision scan). Items still marked WARN in §3 (scheduler resume simulations, malformed rate-config feeds) are static-analysis-only and flagged as such; nothing above is speculation without a quoted line or an executed command.*
