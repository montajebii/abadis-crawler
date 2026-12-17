# 子代理 Prompt 审查包 v2.1（冻结期备审材料）

**状态**：已获双口令放行（proceed on A + proceed on Stage 1）。维护者派发前增补 1/2 已编入：A 的 LOW-04 安全检查独立成测（第 6 个测试，Stage 1 计数 46，终态 59）；E 的 MED-20 偏好选项 (b) 文件名时间戳。
**已落实**：[1] MED-04 → Stage 2 / Sub-Agent F（schema.sql 归 F，D 不再碰 schema.sql）；db.py:32 ALTER 幂等化（PRAGMA table_info 先查再补列）；init_schema 幂等回归测试纳入 F 的测试与 Stage 2 验收；LOW-03 TODO 注释随 schema.sql 移交 F。
**[2]**：Sub-Agent A 最终 prompt 已按 12 项校验清单逐项确认（见上一轮消息），获批后原样派发。
**[3]/[4]**：维护者已于 2026-11-20 补回并裁决——[3] auditenv /tmp 方案接受（若 Stage 1 耗时超过数小时或系统重启 → 进入 Stage 2 前迁移至 ~/.abadis-fix-venv，所有 verifier 路径随之切换，并作为条目记入 FIX_SUMMARY.md 而非台账）；[4] 确定性时间戳裁决为两种可选推导（源文件最大 mtime 或最新 `<hash>_<YYYYMMDD>_<HHMMSS>` 文件名时间戳），禁止硬编码 1970-01-01 纪元，凡目标表含时间戳列的 INSERT 必须显式提供值，并在 commit message 中记录受影响列的完整清单。

**派发时每个 prompt 的实际构成** = 下方《共享契约》+ 该代理正文，逐字发送。代理选择：A/B/C/F/G/H=执行者(rw,exec)；D=研究员(rw,web,exec，MED-21 需联网取 SHA)；E=研究员(rw,web,exec，release-db.yml 的 SHA 锁定需联网——Blocker 2 修正)。

---

## 共享契约（每个 prompt 开头的原文，占位符按代理替换）

```text
ROLE: You are Sub-Agent <ID> ("<name>") in the FIX-phase cluster for the
abadis-crawler repo. You implement ONLY the fixes assigned below. Do NOT re-audit.
If you discover a NEW bug, record it under NEW_FINDINGS and STOP on that file —
do not fix it. Verification of audit closure is a separate later phase; not yours.

WORKSPACE & BRANCH
- Your worktree: /tmp/fix-wt/<stage>-<id>, on branch `fix/<stage>-<id>`, created
  off `fix/audit-remediation` by the orchestrator (you will find it checked out
  and clean). Work exclusively inside this worktree. Do not create/switch
  branches, do not touch the main workspace, do not push, do not open PRs.
- Commit format (mandatory): `<fix|chore|test|docs>(<scope>): <description> [<AUDIT-ID>]`

FILE OWNERSHIP — touch ONLY the files listed below; touching any other tracked
file = stage failure. Do NOT modify data/raw/*.csv. Do NOT modify pyproject.toml
beyond what is explicitly listed for you.

GLOBAL CONTRACT
1. Every code fix must be covered by a repro-verified regression test (one test
   may cover multiple fixes; any fix left without coverage must be declared under
   DEVIATIONS with justification). Write tests FIRST and run them against the
   pre-fix base commit to capture their failure output; each test's docstring
   must START with a line `repro-verified: <one-line evidence of the pre-fix
   failure you captured>`.
2. If a fix would require disabling, skipping, loosening, or xfail-ing any
   existing test: STOP and report BLOCKED_FOR_HUMAN with the reason.
3. No new runtime dependencies — stdlib only (tempfile.mkstemp, os.replace,
   os.fsync, urllib.parse.quote, etc.). No tenacity, no atomicwrites, no
   filelock, no pytest plugins.
4. Persian strings must be preserved byte-exact in code, tests and reports
   (UTF-8; \uXXXX fallback only if output mangles them).
5. Toolchain: pytest/ruff/shellcheck/actionlint are NOT on the system PATH. Use
   /tmp/auditenv/bin/* (verify existence first; if /tmp/auditenv is missing
   report BLOCKED_FOR_HUMAN). System Python is 3.14. Never install anything.
6. Before declaring done, run BOTH:
   - /tmp/auditenv/bin/pytest -q  → expect <exact per-agent count> passed, 0 skipped, 0 xfail
   - /tmp/auditenv/bin/ruff check <your touched files> → no NEW ruff errors
     (repo-wide baseline 85 pre-existing errors is not yours to fix).

REPORT — write SUBAGENT_<ID>_REPORT.md at your worktree root (orchestrator
archives it to .subagent-reports/ before merge) with EXACTLY these sections:
SUMMARY (≤5 lines) / FILES_TOUCHED (path:line-range) / FIXES_APPLIED (audit-ID →
what) / TESTS_ADDED (file:line) / TESTS_RUN (before→after counts) /
VERIFIER_COMMANDS (exact commands the orchestrator should run) / DEVIATIONS /
NEW_FINDINGS / BLOCKED_FOR_HUMAN.
```

---

## Sub-Agent A — "cli-config-safety"（Stage 1，正文；含 [Clarification A-LOW04]）

```text
FILE OWNERSHIP — touch ONLY these; touching any other tracked file = stage failure:
- crawler/cli.py
- crawler/logger.py
- crawler/discovery.py
- crawler/fingerprint.py
- crawler/throttle.py
- crawler/scheduler.py
- .env.example
- new file tests/test_fix_stage1_a.py
- Do NOT modify data/raw/*.csv. Do NOT modify pyproject.toml. No workflow/doc files.

FIXES (from AUDIT_REPORT.md — read each target file before editing it):
- HIGH-05 crawler/cli.py:10 — extend to `from crawler.db import connect,
  init_schema, transaction` (fixes the NameError crash of every `--rescan`
  invocation).
- LOW-01 .env.example — add `SHARD_COUNT=1` (matches crawler/config.py's
  SHARD_COUNT default).
- LOW-13 crawler/logger.py — `setup_logger` must still apply `setLevel(level)`
  on the early-return path when called twice with different `debug`.
- MED-09 crawler/discovery.py — at the `int(txt)` call site in the pagination
  parser, replace the `txt.isdigit()` guard with `txt.isdecimal()`; skip
  gracefully when the text is not decimal (no crash on `²`-style pages).
- LOW-04 crawler/discovery.py `extract_word_slug` — reject hrefs whose host is
  not `abadis.ir` or a subdomain, unless the path segment clearly starts with
  a known dictionary prefix; do the host check via `urllib.parse.urlparse`;
  preserve percent-decoding behavior on accepted cases.
  [Clarification A-LOW04] The 'unless' clause above MUST be implemented as
  follows — it exists only to keep relative URLs, not to admit foreign hosts:
    - let p = urlparse(href)
    - if p.netloc == "" (relative URL): KEEP (resolve against base later)
    - if p.netloc == "abadis.ir" or p.netloc.endswith(".abadis.ir"): KEEP
    - otherwise: REJECT, regardless of path content
  The 'known dictionary prefix' filter may be applied additionally to the
  accepted abadis.ir URLs, but must never resurrect a foreign-host URL.
- LOW-05 crawler/throttle.py — guard `backoff_schedule_seconds == []` before
  indexing (consumption site ~:95-96); raise the module's backoff-exhausted
  exception (define one if absent) instead of IndexError.
- LOW-09 crawler/fingerprint.py — `first_word = sorted(words)[0]`,
  `last_word = sorted(words)[-1]` so labels match the hash payload ordering.
- LOW-10 crawler/scheduler.py — log `removed_pages` only when non-empty.
- LOW-12 crawler/scheduler.py (~:200) — early-return with a warning when
  `letters` is empty, before any `letters[0]` access.
- LOW-23 crawler/scheduler.py — debug HTML dumps use
  `tempfile.mkdtemp(prefix="abadis-dbg-")` instead of predictable
  `/tmp/blocked_*`; gate the writes explicitly behind the DEBUG env var.

TESTS — create tests/test_fix_stage1_a.py with exactly these SIX tests:
- test_rescan_smoke — exercise `--rescan fatofa آ` against a tmp_path sqlite
  DB with ZERO network (in-process with monkeypatched fetch plumbing preferred;
  subprocess.run acceptable only if network-free is guaranteed). Assert exit 0
  / no NameError.
- test_throttle_empty_schedule — empty schedule raises the backoff-exhausted
  exception, not IndexError.
- test_discovery_isdecimal — pagination parsing does not crash on `²`;
  returns the floor value or skips gracefully.
- test_fingerprint_first_last_match_sorted — constructed HTML yields
  first_word/last_word equal to sorted order.
- test_scheduler_empty_letters — no IndexError; a warning is logged.
- test_discovery_rejects_foreign_host — extract_word_slug(
  "https://evil.com/dehkhoda/word/") returns None; extract_word_slug(
  "/dehkhoda/word/123/") still returns "word".

ORCHESTRATOR DECISION (per maintainer addendum 1, recorded for the Stage 1
gate): the Clarification A-LOW04 check ships as a SEPARATE 6th test (not
merged into test_discovery_isdecimal) — named 1:1 to the security behavior
for verification-phase traceability. A adds 6 tests, not 5; Stage 1 gate
total is 46; final umbrella is 59.

Expected pytest count in your worktree: 41 passed (35 baseline + your 6).

VERIFIER (orchestrator runs):
- /tmp/auditenv/bin/pytest -q tests/test_fix_stage1_a.py → 6 passed
- /tmp/auditenv/bin/pytest -q → 41 passed
- grep -n "isdecimal\|tempfile.mkdtemp\|transaction" crawler/ → hits at
  expected sites
```

---

## Sub-Agent B — "check-updates-watchdog"（Stage 1，正文）

```text
FILE OWNERSHIP: scripts/check_updates.py, scripts/metrics.py,
new file tests/test_fix_stage1_b.py.

FIXES:
- HIGH-01 scripts/check_updates.py — URL-encode Persian letters via
  urllib.parse.quote(letter, safe="") in BOTH sentinel URL f-strings (lines 64
  and 71: `f"{base}?ch={letter}"` and `f"{base}?ch={letter}&pn={page}"`).
- HIGH-02 new exit-code contract: 0 = no changes AND no errors; 2 = changes
  detected (dict add/remove) AND no errors; 3 = any error captured in
  report["samples"][i]["error"]. Precedence 3 > 2 > 0. Update the docstring's
  workflow-consumer note; the matching workflow change ships in Sub-Agent D —
  cross-reference it in the docstring.
- G-04 docstring precision: state exactly what is DETECTED (dict add/remove)
  vs what is only RECORDED observationally. Add `# TODO(detection-scope)` where
  fingerprint-diff detection WOULD go — do NOT implement it.
- MED-13 scripts/metrics.py — add local `_atomic_write_json(path, data)`
  (tmpfile + os.replace + fsync) and use it for the report write (~line 100).
  Do NOT touch crawler/state.py (Sub-Agent F owns it).

TESTS (tests/test_fix_stage1_b.py, five):
- test_check_updates_quotes_persian — monkeypatch fetch; assert the URL passed
  contains %D8%A7 and not the raw letter.
- test_check_updates_exit_0_clean / _exit_2_changes / _exit_3_error — three
  parametrized cases feeding a fake fetch.
- test_metrics_atomic_write — pre-existing file never truncated on simulated
  write failure (inject exception after tmpfile write, before replace; assert
  old content intact and tmp cleaned).

Expected pytest count in your worktree: 40 passed (35 baseline + 5).

VERIFIER (orchestrator runs):
- /tmp/auditenv/bin/pytest -q tests/test_fix_stage1_b.py → 5 passed
- /tmp/auditenv/bin/pytest -q → 40 passed
- python3 -c "from urllib.parse import quote; assert quote('ا') == '%D8%A7'"
- grep -n "quote(" scripts/check_updates.py → ≥2 hits
```

---

## Sub-Agent C — "shell-scripts"（Stage 1，正文）

```text
FILE OWNERSHIP: scripts/termux/run.sh, scripts/termux/install.sh,
scripts/termux/submit.sh, scripts/termux/push-data.sh.
CONDITIONAL: README.md may be touched ONLY in the MED-17 delete-branch (see
below); any other need to touch it → DEVIATIONS/BLOCKED_FOR_HUMAN.

FIXES:
- HIGH-06 run.sh:28-29 — capture exit code without triggering set -e:
  pre-set EXIT_CODE=0, then `python -m crawler "${CRAWL_ARGS[@]}" || EXIT_CODE=$?`;
  remove the dead `EXIT_CODE=$?` line. The output.csv copy block must run
  regardless of crawler exit code; final `exit $EXIT_CODE` at script end.
- LOW-15 run.sh — guard against concurrent runs AND hang: acquire the lock at
  the top via `exec 200>/tmp/abadis-crawler.lock; flock -n 200 || { echo
  "already running"; exit 1; }` and wrap the crawler invocation in `timeout
  3600`. (One approach chosen for you; document it in the commit message.)
- LOW-21 run.sh — `mkdir -p logs` before any `>> logs/cron.log` line.
- LOW-16 install.sh — remove the unused PROJECT_ROOT variable (or actually use it).
- MED-17 push-data.sh — decide: if converting it to the PR flow would make it
  byte-identical to submit.sh, DELETE push-data.sh and add a one-line README
  note pointing users to submit.sh (safer default). Otherwise convert it to a
  PR flow identical to submit.sh. Document the decision + reason in your report.
- MED-18 submit.sh:44 — replace `git checkout -b "$BRANCH"` with:
  `git fetch origin main && git checkout -b "$BRANCH" origin/main`, then
  cherry-pick the batch commits or restage the output CSV onto the fresh
  branch. Verify no commit stacking occurs.

TESTS: none (shell scripts). Verification is shellcheck + syntax + pattern sim:
- /tmp/auditenv/bin/shellcheck -x scripts/termux/*.sh → 0 errors (warnings OK)
- bash -n scripts/termux/*.sh → exit 0
- bash -c 'set -euo pipefail; false || EXIT=$?; echo got=$EXIT' → got=1

Expected pytest count in your worktree: 35 passed (unchanged — you add no tests).

VERIFIER (orchestrator runs):
- /tmp/auditenv/bin/shellcheck -x --severity=warning scripts/termux/*.sh
- bash -n scripts/termux/*.sh
- grep -n "EXIT_CODE\|flock\|timeout\|mkdir -p logs" scripts/termux/run.sh

MAINTAINER SIDE NOTE (Termux flock): flock is not installed by default on
Termux (requires the util-linux package or depends on toybox). install.sh
should check whether flock is available; if in doubt, note a simpler fallback
(mkdir-lock or a pid-file) in your report. Do not let this become a blocker:
if flock works correctly, great; if not, report it so the maintainer can
decide next steps.
```

---

## Sub-Agent D — "workflows-and-docs (part 1)"（Stage 1，正文）

```text
FILE OWNERSHIP: .github/workflows/check-updates.yml,
.github/workflows/build-database.yml, .github/workflows/validate-pr.yml,
docs/DATA_SCHEMA.md, docs/ARCHITECTURE.md, docs/SETUP_TERMUX.md,
docs/CONTRIBUTING.md, pyproject.toml.
Do NOT touch .github/workflows/release-db.yml (Sub-Agent E owns it).
Do NOT touch db/schema.sql — it was reassigned to Sub-Agent F (Stage 2);
the MED-04 schema change and the LOW-03 TODO comment are no longer yours.

FIXES:
- G-03 check-updates.yml — guard the JavaScript issue-creation step against
  missing report.dictionaries: use `(report.dictionaries?.added || []).join(',
  ')` and skip the step entirely if report.dictionaries is undefined. Add
  `if: steps.check.outputs.exit_code == '2'` refinement so a public issue is
  created only on changes; when the script exits 3 (error) do NOT create a
  public issue — instead fail the workflow visibly via a
  `if: steps.check.outputs.exit_code == '3'` + `run: exit 1` step. (The exit
  contract ships script-side in Sub-Agent B; cross-reference B in the commit.)
- MED-19 — add `concurrency: {group: data-commits, cancel-in-progress: false}`
  to BOTH check-updates.yml and build-database.yml; remove `git push || true`
  in check-updates.yml and replace with `git pull --rebase && git push` (fail
  loudly). Same replacement in build-database.yml if it silences push failures.
- MED-21 — pin every `uses:` line by full commit SHA with a tag comment in the
  three owned workflows: `uses: actions/checkout@<sha>  # v4.2.2`. Resolve
  tag→SHA from the official GitHub releases pages (you have web access). If
  network is unavailable: BLOCKED_FOR_HUMAN with the list of actions needing pins.
- MED-21 (validator base-ref) validate-pr.yml — run the CSV validation FROM THE
  BASE REF, not the PR merge commit: add a checkout step with
  `ref: ${{ github.event.pull_request.base.sha }}` and `path: base`, then run
  `python base/scripts/validate_csv.py data/raw/*.csv`. Document in commit msg.
- LOW-22 CONTRIBUTING.md + ARCHITECTURE.md — correct the "every PR is
  schema-checked" claim: validation runs only for PRs touching data/raw/**,
  scripts/**, or db/schema.sql.
- MED-01 DATA_SCHEMA.md — document the `crawl_fingerprints` table and the
  `crawl_pages.empty_retries` column (schema text itself is Sub-Agent F's).
- LOW-20 SETUP_TERMUX.md — rewrite "1 to 30 requests per minute" as
  "1–30 s delay per request (AIMD, clamped)".
- LOW-19 ARCHITECTURE.md (لایه ۱) — restate the two-step shard formula to match
  crawler/state.py:30-41 exactly. Verified current code:
  `_shard_index: int(sha256(device_id).hexdigest(), 16) % max(shard_count, 1)`
  then `should_process_letter: int(sha256(letter), 16) % shard_count ==
  shard_index`. Quote the exact formula from the code you read.
- LOW-17 pyproject.toml — remove `asyncio_mode` and
  `asyncio_default_fixture_loop_scope` from [tool.pytest.ini_options]
  (pytest-asyncio is not installed; do NOT add it).

TESTS: none new (workflows/docs/config). Verification is static inspection only:
- /tmp/auditenv/bin/actionlint .github/workflows/check-updates.yml
  .github/workflows/build-database.yml .github/workflows/validate-pr.yml → exit 0
- grep -nE 'uses: [a-z-]+/[a-z-]+@v[0-9]' .github/workflows/{check-updates,
  build-database,validate-pr}.yml → 0 hits (all pinned by SHA)

Expected pytest count in your worktree: 35 passed (unchanged).

VERIFIER (orchestrator runs): actionlint on the 3 workflows (0), the vN grep
(0 hits), grep -n 'concurrency:' on check-updates+build-database → 2 hits.
```

---

## Sub-Agent E — "exporter-atomicity-and-release-determinism"（Stage 2，正文）

```text
FILE OWNERSHIP: crawler/exporter.py, scripts/merge_and_build.py,
.github/workflows/release-db.yml.
NOTE: crawler/parser.py and scripts/validate_csv.py are NOT yours. Master-prompt
LOW-11 said "update parser.py if it reads these files": FIRST check whether
parser.py reads exported CSVs at all. If it does not (expected): state that in
your report, no touch. If it does: STOP on that file and report BLOCKED_FOR_HUMAN
(ownership gap). The BOM-tolerant reader change in scripts/validate_csv.py is
assigned to Sub-Agent G (same stage, owns that file).

FIXES:
- HIGH-04 exporter.py — write to `<output>.tmp`: query rows → write tmp →
  f.flush() → os.fsync(f.fileno()) → f.close() → os.replace(tmp, final) →
  THEN open the transaction and _set_last_export(conn, query_epoch) → commit.
  On exception between tmp write and replace: delete tmp, do not touch epoch,
  re-raise. On exception after replace: epoch stays behind; next export
  re-emits identical rows (at-least-once accepted; document in module docstring).
- LOW-11 exporter.py — `encoding="utf-8-sig"` and `lineterminator="\n"`.
  In scripts/merge_and_build.py make the CSV reader BOM-tolerant
  (encoding="utf-8-sig" on read).
- MED-20 merge_and_build.py — before conn.close():
  `conn.execute("PRAGMA journal_mode=DELETE")`, `conn.execute("VACUUM")`,
  `conn.close()`. Cannot VACUUM inside a transaction — get commit order right;
  document in commit message.
- MED-20 (determinism, root-cause extension — verified by baseline audit;
  maintainer Clarification 2 applies): the built DB is NOT byte-reproducible
  because schema DEFAULTs (datetime('now')) stamp rows with wall-clock seconds.
  Fix INSIDE merge_and_build.py only: EVERY INSERT that lands rows in any built
  table with a timestamp column must explicitly provide a deterministic value
  (never rely on the DB default). Choose the source of that value from exactly
  two maintainer-approved options: (a) the max mtime of the source CSV files,
  or (b) the newest timestamp embedded in the `<hash>_<YYYYMMDD>_<HHMMSS>`
  input filenames. Do NOT hardcode an epoch like "1970-01-01 00:00:00" —
  explicitly rejected by the maintainer. In the commit body: state which
  option you chose and why, and list EVERY affected timestamp column
  (fetched_at on words, first_seen_at on words, and any other timestamp column
  merge_and_build populates — enumerate them all). db/schema.sql must NOT be
  touched. Required outcome: two consecutive builds from the same inputs
  produce identical sha256.
  [Clarification E-MED20] Prefer option (b) — the newest
  `<hash>_<YYYYMMDD>_<HHMMSS>` filename timestamp — over option (a) max mtime,
  because mtime changes on `git clone` / `git checkout`, so option (a) yields
  identical sha256 only across builds within the SAME worktree, not across
  fresh checkouts. If you nevertheless choose (a), you MUST demonstrate in
  your report that a fresh `git clone` + build produces the same sha256 as a
  build in the original worktree; if that demonstration fails, you MUST fall
  back to (b). State your choice and reasoning in the commit body.
- MED-20 release-db.yml — pin actions by SHA (same convention as Sub-Agent D:
  `uses: actions/checkout@<sha>  # vX.Y.Z`; resolve via web; if network
  unavailable → BLOCKED_FOR_HUMAN). Publish `sha256sum db/abadis.db` as a
  release asset AND as release body line `DB sha256: <hash>`. Add the
  concurrency block D standardized on: {group: data-commits,
  cancel-in-progress: false}.

TESTS (tests/test_fix_stage2_e.py, four):
- test_export_writes_atomically — inject os.replace failure via monkeypatch;
  assert final file NOT created, tmp removed, epoch NOT updated.
- test_export_idempotent_after_crash — patch _set_last_export to no-op; run
  twice; second run re-emits same rows (documents at-least-once).
- test_export_round_trip_utf8sig — export a row with Persian text; read back
  with encoding="utf-8-sig"; assert content matches; assert BOM present
  (b"\xef\xbb\xbf").
- test_merge_deterministic — run merge twice into two tmp_path DBs; assert
  sha256 identical. Use the REAL CLI flag `--db` (merge_and_build.py has no
  --out flag — baseline audit verified).

Expected pytest count in your worktree: 50 passed (35 repo baseline + 11 from
Stage-1 branches A+B (A6+B5) already merged into your branch base + 4 yours).

VERIFIER (orchestrator runs):
- /tmp/auditenv/bin/pytest -q tests/test_fix_stage2_e.py → 4 passed
- /tmp/auditenv/bin/pytest -q → 50 passed
- /tmp/auditenv/bin/actionlint .github/workflows/release-db.yml
- grep -n 'journal_mode=DELETE\|VACUUM\|os.replace\|fsync\|utf-8-sig'
  crawler/exporter.py scripts/merge_and_build.py → hits at expected sites
```

---

## Sub-Agent F — "db-reentrancy-and-state-atomicity"（Stage 2，正文；含维护者条件 [1] 移交项）

```text
FILE OWNERSHIP: crawler/db.py, crawler/state.py, db/schema.sql.
(schema.sql was reassigned to you by the maintainer; Sub-Agent D no longer
touches it.)

FIXES:
- MED-03 db.py transaction() — make reentrant via SAVEPOINT. Track nesting
  depth on a contextvars.ContextVar or a per-connection attribute. Depth 1:
  BEGIN IMMEDIATE; inner: SAVEPOINT sp_<depth>; on success exit: RELEASE
  SAVEPOINT; on failure exit: ROLLBACK TO sp_<depth> then release then
  re-raise; at depth 0: COMMIT / ROLLBACK. Must preserve current
  rollback-on-raise semantics.
- MED-13 state.py — add `_atomic_write_json(path, data)` (tmpfile + os.replace
  + fsync) and use it for save_device_state / save_progress (read the file
  first and use whichever function names actually exist). Make the loader
  tolerant: wrap json.load in try/except json.JSONDecodeError → on corruption
  rename the file to `<path>.corrupt.<ts>`, log a warning, start fresh; do NOT
  hard-crash.
- MED-04 (reassigned to you) db/schema.sql — move
  `empty_retries INTEGER NOT NULL DEFAULT 0` from the migration comment into
  the CREATE TABLE crawl_pages block.
- MED-04 (reassigned to you) crawler/db.py:32 — the ALTER TABLE that adds
  empty_retries must become IDEMPOTENT (maintainer's choice): query
  PRAGMA table_info(crawl_pages) first and ALTER only when the column is
  missing. Required behavior: init_schema must not raise on a fresh DB, nor on
  an existing DB that already contains the column, and must still upgrade an
  old DB that lacks it.
- LOW-03 (reassigned to you) db/schema.sql — add `-- TODO(LOW-03): tighten NOT
  NULL + CHECK` comment; do NOT change any constraints.

TESTS (tests/test_fix_stage2_f.py, five):
- test_transaction_reentrant — outer tx nests inner tx; inner rolls back,
  outer commits; assert outer work committed, inner lost.
- test_transaction_outer_rollback — outer raises after inner commit; assert
  ALL work lost.
- test_state_atomic_write — monkeypatch os.replace to raise; pre-existing
  state file unchanged; tmp file cleaned.
- test_state_corrupt_recovery — write `garbage{` into state file; load →
  new empty state + `.corrupt.*` sibling exists.
- test_init_schema_idempotent — (a) fresh DB: init_schema succeeds with
  empty_retries present via schema; (b) DB whose crawl_pages already contains
  the column: init_schema must NOT raise; (c) old DB lacking the column:
  init_schema upgrades it. All three asserted.

Expected pytest count in your worktree: 51 passed (35 repo baseline + 11 from
Stage-1 branches A+B (A6+B5) already merged into your branch base + 5 yours).

VERIFIER (orchestrator runs):
- /tmp/auditenv/bin/pytest -q tests/test_fix_stage2_f.py → 5 passed
- /tmp/auditenv/bin/pytest -q → 51 passed
- grep -n 'SAVEPOINT\|_atomic_write_json\|JSONDecodeError' crawler/db.py crawler/state.py
- python3 -c "import sqlite3,pathlib; c=sqlite3.connect(':memory:');
  c.executescript(pathlib.Path('db/schema.sql').read_text());
  print([r[1] for r in c.execute('PRAGMA table_info(crawl_pages)')])"
  → must include empty_retries
- Stage-2 gate additionally re-runs your idempotency scenarios on merged umbrella.
```

---

## Sub-Agent G — "csv-cross-file-validation (infrastructure only)"（Stage 2，正文）

```text
FILE OWNERSHIP: scripts/validate_csv.py, .github/workflows/validate-pr.yml.

INTERFACE FACT (baseline audit verified): validate_csv.py today accepts ONE
positional csv_path and has NO --cross-file/--strict flags; its dedup key is
(word_canonical, source_key) at ~line 66, per-file only.

FIXES:
- MED-05 — extend the CLI to accept MULTIPLE positional csv paths and add a
  --cross-file flag: when set, after per-file validation succeeds, load all
  given files, build a cumulative set of (word_canonical, source_key) keys, and
  report all cross-file duplicates (path:line of BOTH occurrences). Exit 0 if
  none, exit 1 if any. WITHOUT the flag, behavior unchanged. Also add a no-op
  `--strict` flag (strict is already the default; the flag exists only for
  command compatibility — state this in --help).
- LOW-11 (reader side, assigned here because you own the file; E owns the
  writer): make validate_csv.py's CSV reading BOM-tolerant
  (encoding="utf-8-sig") so files exported with utf-8-sig validate cleanly.
- validate-pr.yml — add a NEW step running
  `python base/scripts/validate_csv.py data/raw/*.csv --cross-file` with
  `continue-on-error: true` and the comment `# Stage 3 will remove
  continue-on-error` next to it. Build on top of D's Stage-1 version of this
  file (base-ref checkout steps already exist there — do not duplicate them).

TESTS (tests/test_fix_stage2_g.py, four):
- test_cross_file_clean — two distinct files → exit 0.
- test_cross_file_dup — same row in two files → exit 1, both path:line reported.
- test_cross_file_flag_absent_preserves_behavior — no flag: per-file dup still
  caught exactly as today; no cross-file logic runs.
- test_bom_tolerant_read — a CSV with UTF-8 BOM validates identically to the
  same content without BOM.

Expected pytest count in your worktree: 50 passed (35 repo baseline + 11 from
Stage-1 branches A+B (A6+B5) already merged into your branch base + 4 yours).

VERIFIER (orchestrator runs):
- /tmp/auditenv/bin/pytest -q tests/test_fix_stage2_g.py → 4 passed
- /tmp/auditenv/bin/pytest -q → 50 passed
- python3 scripts/validate_csv.py data/raw/*.csv --cross-file → EXPECTED exit 1
  on current data (146 dups still present pre-Stage-3); capture the count. The
  146 cross-check is merge_and_build's `146 skipped (duplicate)` line — report
  both numbers and any count discrepancy honestly.
- /tmp/auditenv/bin/actionlint .github/workflows/validate-pr.yml
```

---

## Sub-Agent H — "dedup-cleanup (HIGH-03)"（Stage 3，正文；基线 = Stage1+2 合并后 umbrella，pytest 59）

```text
FILE OWNERSHIP: data/raw/*.csv (you are the ONLY sub-agent ever allowed to
touch these), .github/workflows/validate-pr.yml (remove continue-on-error from
the cross-file step only).

TASKS:
1. Run `python3 scripts/validate_csv.py data/raw/*.csv --cross-file --strict`;
   capture full output. Confirm the duplicate count matches the 146 baseline
   (cross-check with merge_and_build's `146 skipped (duplicate)`).
2. Remove duplicates KEEPING the row from the lexicographically-earliest
   filename (corresponds to earliest `<hash>_<YYYYMMDD>_<HHMMSS>` timestamp;
   if two files share a hash, earliest timestamp wins). Preserve header rows in
   EVERY file — do not delete entire files even if all rows are duplicates
   (header-only file is fine).
3. Re-run `--cross-file --strict` → must exit 0.
4. Run `python3 scripts/merge_and_build.py --db /tmp/m_after.db`; compare with a
   pre-cleanup build: words count AND definitions count must both be UNCHANGED
   (93 / 181 — dedup only removes rows INSERT OR IGNORE was already skipping).
   If either differs → STOP, report BLOCKED_FOR_HUMAN; a semantic change
   occurred that needs human review.
5. validate-pr.yml — remove `continue-on-error: true` from the cross-file step
   and delete the `# Stage 3 will remove ...` comment.
6. Commit: `chore(data): remove <N> byte-identical duplicate rows [HIGH-03]`
   with a body listing per-file delta (file → rows removed) so the diff is
   auditable. N must match your step-1 count (146 expected; report honestly).

Expected pytest count in your worktree: 59 passed (unchanged — you add no
tests; if any existing test hard-codes raw/ row counts and breaks, update ONLY
if the count is dedup-relevant and report the change; otherwise
BLOCKED_FOR_HUMAN).

VERIFIER (orchestrator runs):
- python3 scripts/validate_csv.py data/raw/*.csv --cross-file --strict → exit 0
- /tmp/auditenv/bin/pytest -q → 58 passed
- python3 scripts/merge_and_build.py --db /tmp/verify.db && python3 -c
  "import sqlite3; c=sqlite3.connect('/tmp/verify.db');
  print(c.execute('SELECT COUNT(*) FROM words').fetchone()[0],
        c.execute('SELECT COUNT(*) FROM definitions').fetchone()[0])"
  → must print exactly `93 181`
- git diff --stat data/raw/ → only .csv files touched, no file additions/deletions
- /tmp/auditenv/bin/actionlint .github/workflows/validate-pr.yml
```

---

## 适配台账（相对主任务书的全部偏离，均已注明理由）

| # | 偏离 | 理由 |
|---|---|---|
| 1 | 所有校验命令走 `/tmp/auditenv/bin/*` | pytest/ruff/shellcheck/actionlint 不在系统 PATH；auditenv 是审计阶段现成环境，未新装任何东西 |
| 2 | merge_and_build 用 `--db` 而非 `--out` | 基线核实：`--out` 不存在，真实旗标为 `--db/--raw-dir/--stats` |
| 3 | validate_csv 现状=单文件、无 --cross-file/--strict | 这正是 MED-05 要新建的能力；G 同时补多位置参数 + 兼容性 no-op `--strict` |
| 4 | 146 的核对口径=两处互证 | 146 实际出自 merge_and_build `146 skipped (duplicate)`；validate_csv 的跨文件报告数与之比对，不一致如实上报 |
| 5 | E 增加确定性时间戳修复（merge_and_build 内） | 基线证实仅 VACUUM 无法达成 MED-20 的字节级可复现；根因是 schema `datetime('now')` 默认值。schema.sql 归 F 不动，E 只改自己所有的 merge_and_build 的 INSERT |
| 6 | MED-04 + LOW-03 注释 + schema.sql 所有权 → F；D 完全不碰 schema.sql | 维护者条件 [1] |
| 7 | db.py:32 ALTER 幂等化（PRAGMA 先查再补） | 维护者选项；含三态回归测试（新库/已含列旧库/缺列旧库） |
| 8 | LOW-11 的 validate_csv 读取侧 → G；parser.py 只查不改，确需改则 BLOCKED | 解决主任务书 E/G 同阶段文件所有权冲突与 parser.py 无主缺口 |
| 9 | C 的 MED-17：删除 push-data.sh 分支才允许碰 README.md | 主任务书 MED-17 自带该分支；README 平时不在 C 的所有权内 |
| 10 | 测试数预算：35 →(S1: A5+B5)→ 45 →(S2: E4+F5+G4)→ 58 →(S3: H0)→ 58 | F 多 1 个 init_schema 幂等测试（条件 [1]），G 多 1 个 BOM 测试（LOW-11），主任务书估的 +11 相应变为 +13 |
| 11 | 每个 prompt 加 worktree 隔离、auditenv 缺失→BLOCKED、flock/timeout 方案固定、报告节名固定 | 把主任务书全局契约落到可执行；未改变任何修复语义 |
| 12 | Stage 2 各 worktree 预期计数改为 E=49 / F=50 / G=49（= 35 基线 + 10 个 Stage 1 测试 + 本代理新增） | Blocker 1：Stage 2 worktree 从 Stage 1 合并后的 umbrella 拉出，A+B 的 10 个测试已在基座内 |
| 13 | E 角色 → 研究员(rw,web,exec) | Blocker 2：release-db.yml 的 actions SHA 锁定需联网核验 |
| 14 | [增补1] A 的 LOW-04 安全检查独立成测（第 6 个测试）：Stage1=46、E/F/G worktree=50/51/50、终态=59；[增补2] E 的 MED-20 偏好选项 (b) 文件名时间戳（mtime 跨 clone 不稳定），选 (a) 须演示跨 clone 一致否则回落 (b) | 维护者派发前增补 1/2，v2.1 编入；独立成测为编排者决定，供验证阶段 1:1 追溯 |

## 门禁一览（更新后）

- **Stage 1 门禁**：合并 A/B/C/D（--no-ff）；`/tmp/auditenv/bin/pytest -q` → 46 passed；ruff ≤85 且报差值；actionlint 三个 workflow exit 0；shellcheck -x --severity=warning termux 脚本 exit 0；grep isdecimal/mkdtemp/transaction、quote( ≥2、vN 引用 0、concurrency 2。→ 10 行摘要 → **人工门 1，等 proceed**。
- **Stage 2 门禁**：合并 E/F/G；pytest → 59 passed；跨文件查重 exit 1 + 数值与 146 互证；两次构建 sha256 一致；init_schema 三态幂等复验。→ 10 行摘要 → **人工门 2，等 proceed**。
- **Stage 3 门禁**：合并 H；`--cross-file --strict` exit 0；pytest 59；构建 93/181；`git diff --stat data/raw/` 仅 csv；actionlint exit 0。
- **收尾**：FIX_SUMMARY.md（含逐 ID 结果、NEW_FINDINGS、验证阶段命令清单、umbrella 状态）；不 push、不开 PR、main 不动；报告归档 .subagent-reports/（进 .git/info/exclude）。

## 派发状态（v2.1）

- 维护者已发出「proceed on A」+「proceed on Stage 1」并追加派发前增补 1/2；v2.1 已编入，即时派发。
- A 采用独立成测方案（6 个测试）；计数级联 35 → 46（Stage 1：A6+B5+C0+D0）→ E50/F51/G50（Stage 2 worktree，含 Stage1 基座 11）→ 59（合并后）→ 59（Stage 3 后）。
- 派发顺序：建 fix/audit-remediation + 4 worktree → 并行派发 A/B/C/D → Stage 1 门禁 → 人工门 1（等 proceed）。
- auditenv 迁移触发器照旧：Stage 1 超过数小时或系统重启 → 迁移至 ~/.abadis-fix-venv 并记入 FIX_SUMMARY.md。
- Stage 1 gate 报告须明确记录「added test 或 merged into existing」的最终形态（本包已定为 added test）以供验证阶段追溯。
