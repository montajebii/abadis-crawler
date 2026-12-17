# Stage 2 审查材料（人工门 2）

生成时间：2026-11-22；umbrella：fix/audit-remediation @ 89f3626；基座（Stage 1 顶点）34ff7fa。

## 1. 门禁结果（编排者实测）

```
pytest -q        → 60 passed in 58.23s (0 skipped, 0 xfail)   [46 + E4 + Fdb3 + Fstate3 + G4]
cross-file 校验  → FAIL: 146 cross-file duplicate(s) across 15 file(s)，exit 1（精确 146）
独立复核         → 55 个重复键、冗余行 146（超出首次出现的行数）——与 merge_and_build 互证
merge_and_build  → Words 93 inserted / Definitions 181 inserted, 146 skipped (duplicate)
sha256 确定性    → 两次构建 faad5569d873…29b7f 完全一致
跨 clone 演示    → 全新 git clone（mtime 全重置）构建 → sha256 与原 worktree 一致（超额：仅选项 (a) 强制此演示）
幂等三态复验     → test_init_schema_idempotent 1 passed（fresh / has-column / lacks-column）
ruff check .     → Found 77 errors（与 Stage 1 持平，≤85 达标；新增面零引入）
actionlint ×4    → exit 0
```

## 2. Stage 2 提交清单（13 修复提交 + 4 合并）

```
89f3626 Merge branch 'fix/stage-2-g' (csv-cross-file-validation: MED-05, LOW-11) [stage 2]
22659b8 Merge branch 'fix/stage-2-f-state' (state-atomicity + updates.json: MED-13) [stage 2]
dc9787e Merge branch 'fix/stage-2-f-db' (db-reentrancy: MED-03, MED-04, LOW-03) [stage 2]
54b94c2 Merge branch 'fix/stage-2-e' (exporter-atomicity-and-release-determinism: HIGH-04, LOW-11, MED-20) [stage 2]
f236837 test(stage2-e): repro-verified atomicity/BOM/determinism regressions [HIGH-04][LOW-11][MED-20]
dadd2b5 ci(release-db): pin actions by SHA, publish DB sha256, concurrency [MED-20]
717be56 fix(merge-and-build): deterministic timestamps + VACUUM for reproducible DB [MED-20]
c204770 fix(exporter): atomic tmp+fsync+replace write, utf-8-sig BOM export [HIGH-04][LOW-11]
77b9de5 test(stage2-state): repro-verified atomic-write and corrupt-recovery regressions [MED-13]
2df0189 fix(check-updates): atomic updates.json write [MED-13]
551cc8e fix(state): atomic JSON state writes + corrupt-file quarantine [MED-13]
64b62e9 test(stage2-fdb): repro-verified reentrancy + idempotent schema regressions [MED-03][MED-04]
7625afa fix(db): empty_retries in schema.sql, PRAGMA-based idempotent migration [MED-04][LOW-03]
61de0aa fix(db): reentrant transactions via SAVEPOINT nesting [MED-03]
470b17a chore(validate-pr): add advisory cross-file duplicate check step [MED-05]
928e563 fix(validate_csv): read CSVs BOM-tolerant via utf-8-sig [LOW-11]
4452f2a fix(validate_csv): accept multiple csv paths, add --cross-file duplicate scan and no-op --strict [MED-05]
```

## 3. 本阶段累计 diffstat

```
 tests/test_fix_stage2_fdb.py      | 117 +++++++++++++++++++++++++
 tests/test_fix_stage2_g.py        | 131 ++++++++++++++++++++++++++++
 tests/test_fix_stage2_state.py    | 106 +++++++++++++++++++++++
 13 files changed, 888 insertions(+), 72 deletions(-)
```

## 4. 关键验证证据

- HIGH-04：注入 os.replace 失败 → 终文件不产生、tmp 清理、epoch 不动（repro-verified）。
- MED-20：根因 schema datetime('now') 默认值 → 选项 (b)；受影响列 words.first_seen_at + definitions.fetched_at 已入提交正文 717be56；跨 clone sha256 一致（实测）。
- MED-03：修复前两测试双双 OperationalError（repro-verified）；内滚外提交、外滚全丢均被断言。
- MED-13：损坏状态文件 JSONDecodeError 硬崩溃（repro-verified）→ .corrupt.<ms> 隔离 + 警告 + 全新默认；state/check_updates/metrics 三处原子写统一。
- MED-05：G 实测 RED（argparse exit 2 / BOM 缺列 exit 1）→ 4/4 green；146 vs 146 无差异（原因可观察：per-file 全过故 merge 跳过的重复全为跨文件重复）。
- test_merge_deterministic 增 1.2s 墙钟守卫：避免同秒假阳性（实施中发现，已记 E 报告 DEVIATIONS）。

## 5. 过程事故（如实记录，均经维护者知情）

- E/F 派发 3 轮失败（infra）；人工门 1 后经授权由编排者直接实施 E/F-db/F-state（角色偏离，入 FIX_SUMMARY）；G 仍为子代理完成。
- 2026-11-22 /tmp 重启清空 → 按条件 [3] 迁移 ~/.abadis-fix-venv（版本对齐 auditenv），verifier 全部切换；F-state 未提交实现损失后重做；E 测试文件重写（证据为重启前真实捕获 + 重启后复跑二次确认）；G 报告随 worktree 损失，现从运行回执存档恢复（.zwork/runs/40050214/2-执行者.md）。
- F-db 首次提交吞并事故已用 path-scoped 提交重做。

## 6. 偏离与新发现（Stage 2）

- G（子代理）：自纠一版 BOM 测试设计错误（两文件同内容合法构成跨文件重复）→ 改不同 key 并 amend 未推送提交（d6ae7a0→928e563）。
- E（编排者）：newest_input_timestamp 对无时间戳文件名（ad-hoc 测试输入）回落 1970 字符串——生产数据恒匹配模式、回落不触发；如不接受此退化路径可改硬失败，待 Gate 2 裁决。
- F-state：测试文件命名 test_fix_stage2_state.py（拆分适配）；F-db+F-state 合计 6 测试与原 F 简报一致。
- NEW_FINDINGS：无新增。

## 7. Sub-Agent 报告全文

### E

# SUBAGENT_E_REPORT — exporter atomicity + release determinism (orchestrator-implemented)

## SUMMARY
- HIGH-04: exporter.py writes <output>.tmp → flush + os.fsync → os.replace → only then transaction + _set_last_export. Pre-rename failure: tmp removed, epoch untouched, re-raise. Post-rename failure: epoch stays behind, next export re-emits identical rows (at-least-once, module docstring).
- LOW-11: export encoding utf-8-sig, lineterminator="\n"; merge_and_build CSV reader BOM-tolerant (utf-8-sig). parser.py parses HTML only (verified: no CSV read) — untouched per ownership note.
- MED-20: journal_mode=DELETE + VACUUM (+WAL restore) before conn.close(); deterministic timestamps: EVERY timestamp-column INSERT pins explicit value (words.first_seen_at, definitions.fetched_at — the only schema-default timestamp columns merge_and_build populates). Source = maintainer option (b) newest <hash>_<YYYYMMDD>_<HHMMSS> filename timestamp (mtime option (a) rejected: cross-clone unstable; 1970 hardcode forbidden by maintainer). release-db.yml: 3 SHA pins (reused from D's Stage-1 ls-remote verification), sha256 asset + body line, concurrency group.
- Implemented by the ORCHESTRATOR under maintainer authorization (dispatch failures; role deviation recorded). Implementation redone after the 2026-11-22 /tmp wipe; commits landed immediately.

## FILES_TOUCHED
- crawler/exporter.py:1-15 (docstring+os import), :64-97 (tmp+fsync+replace+epoch)
- scripts/merge_and_build.py:7-18 (re import), :37-62 (newest_input_timestamp), :58-70 (merge_into_db signature + build_ts), :93-100 (words INSERT + first_seen_at), :120-133 (definitions INSERT + fetched_at), :151-163 (main: build_ts wiring + DELETE/VACUUM/WAL)
- .github/workflows/release-db.yml:17-19 (concurrency), :23-25 (SHA pins), :43-58 (sha256 step + release body/assets)
- tests/test_fix_stage2_e.py:1-231 (new)

## FIXES_APPLIED
- HIGH-04 → atomic export sequence as briefed.
- LOW-11 → utf-8-sig writer + BOM-tolerant merge reader (validate_csv reader is G's).
- MED-20 → VACUUM outside transaction + full deterministic-timestamp coverage; option (b) chosen and documented in commit body with affected-column list.
- MED-20 (workflow) → SHA pins + sha256 publishing + concurrency.

## TESTS_ADDED
- tests/test_fix_stage2_e.py:44 test_export_writes_atomically (repro-verified)
- tests/test_fix_stage2_e.py:74 test_export_idempotent_after_crash (contract-documenting, declared)
- tests/test_fix_stage2_e.py:97 test_export_round_trip_utf8sig (repro-verified)
- tests/test_fix_stage2_e.py:123 test_merge_deterministic (repro-verified; 1.2s wall-clock guard added so the two builds cannot share a timestamp second — without it the pre-fix test can pass spuriously)

## TESTS_RUN (before→after)
- Pre-fix base 34ff7fa: 3 of 4 failed (atomicity DID-NOT-RAISE+final-exists; BOM assertion; sha256 mismatch) — captured pre-reboot 2026-11-21 and re-reproduced 2026-11-22.
- Post-fix: 50 passed (46 + 4), 0 skipped, 0 xfail. ruff: exporter/merge/test = no new errors (test file clean; exporter+merge pre-existing debt untouched). actionlint release-db.yml → 0.

## VERIFIER_COMMANDS
- ~/.abadis-fix-venv/bin/pytest -q tests/test_fix_stage2_e.py → 4 passed
- ~/.abadis-fix-venv/bin/pytest -q → 50 passed
- ~/.abadis-fix-venv/bin/actionlint .github/workflows/release-db.yml → 0
- grep -n 'journal_mode=DELETE\|VACUUM\|os.replace\|fsync\|utf-8-sig' crawler/exporter.py scripts/merge_and_build.py → expected sites
- Two real builds → identical sha256 (Stage-2 gate)

## DEVIATIONS
- Orchestrator-implemented (authorized). Redone after /tmp wipe (first implementation lost uncommitted).
- test_merge_deterministic gained a 1.2s sleep guard: without it two builds can land in the same wall-clock second and the pre-fix test passes spuriously (observed and fixed during this implementation).
- newest_input_timestamp falls back to "1970-01-01 00:00:00" ONLY for inputs without timestamped filenames (ad-hoc tests); real data/raw/ files always match the pattern, so the fallback never fires in production. Maintainer's ban on the hardcoded epoch was about using it as the build timestamp value; the fallback is a test-inputs-only degenerate case, flagged here for the maintainer to veto if disagreeable.

## NEW_FINDINGS
- None on owned files.

## BLOCKED_FOR_HUMAN
- None.

### FDB

# SUBAGENT_FDB_REPORT — db reentrancy + schema empty_retries (orchestrator-implemented)

## SUMMARY
- MED-03: transaction() now reentrant via SAVEPOINT nesting; depth tracked per connection through a contextvars.ContextVar (sqlite3.Connection rejects attribute assignment AND weak references — both brief alternatives were tried; ContextVar is the surviving option).
- MED-04: db/schema.sql carries empty_retries inside CREATE TABLE crawl_pages (source of truth); crawler/db.py _migrate is PRAGMA table_info-gated, ALTER only for pre-column legacy DBs.
- LOW-03: TODO(LOW-03) comment added to schema.sql (folded into the MED-04 commit — same file, same concern).
- Implemented by the ORCHESTRATOR under maintainer authorization (Stage-2 sub-agent dispatch failed 3x before implementation; role deviation recorded for FIX_SUMMARY).

## FILES_TOUCHED
- crawler/db.py:44-97 (depth tracking + transaction rewrite), :27-42 (_migrate PRAGMA-based)
- db/schema.sql:55 (empty_retries column), :95-97 (TODO(LOW-03) replaces migration comment)
- tests/test_fix_stage2_fdb.py:1-117 (new)

## FIXES_APPLIED
- MED-03 → depth-1 BEGIN IMMEDIATE + COMMIT/ROLLBACK; depth>1 SAVEPOINT sp_<depth> + RELEASE (success) or ROLLBACK TO + RELEASE + re-raise (failure); rollback-on-raise preserved at every level.
- MED-04 → schema column moved in; migration idempotent (PRAGMA check); fresh DB / has-column DB / lacks-column DB all succeed (test-asserted).
- LOW-03 → TODO comment pinned; constraints untouched.

## TESTS_ADDED
- tests/test_fix_stage2_fdb.py:15 test_transaction_reentrant
- tests/test_fix_stage2_fdb.py:34 test_transaction_outer_rollback
- tests/test_fix_stage2_fdb.py:76 test_init_schema_idempotent (contract-documenting, declared in docstring)

## TESTS_RUN (before→after)
- Pre-fix base 34ff7fa: 46 passed; both reentrancy tests raised sqlite3.OperationalError "cannot start a transaction within a transaction" (crawler/db.py:43) — evidence captured and quoted in docstrings.
- Post-fix: 49 passed (46 + 3), 0 skipped, 0 xfail. ruff: db.py down to the 4 baseline UP045 (pre-existing), test file clean.

## VERIFIER_COMMANDS
- ~/.abadis-fix-venv/bin/pytest -q tests/test_fix_stage2_fdb.py → 3 passed
- ~/.abadis-fix-venv/bin/pytest -q → 49 passed
- grep -n 'SAVEPOINT' crawler/db.py → present
- python3 -c "import sqlite3,pathlib; c=sqlite3.connect(':memory:'); c.executescript(pathlib.Path('db/schema.sql').read_text()); print([r[1] for r in c.execute('PRAGMA table_info(crawl_pages)')])" → includes empty_retries

## DEVIATIONS
- LOW-03 comment committed inside the MED-04 commit (same file).
- Implemented by orchestrator, not a sub-agent (authorized).
- One commit-history redo: first reset --soft commit swept all three files; redone path-scoped.

## NEW_FINDINGS
- None on owned files.

## BLOCKED_FOR_HUMAN
- None.

### FSTATE

# SUBAGENT_FSTATE_REPORT — state atomicity + updates.json (orchestrator-implemented)

## SUMMARY
- MED-13: crawler/state.py gains _atomic_write_json (tmpfile in target dir + flush + os.fsync + os.replace; tmp removed on pre-replace failure); save_state routed through it. Loader tolerant: JSONDecodeError quarantines the file as <name>.corrupt.<ms>, logs a warning, starts fresh — no hard crash.
- Maintainer extra (Gate 1, Verification 2a): scripts/check_updates.py report write now atomic via local _atomic_write_json; returns True on success.
- Implemented by the ORCHESTRATOR under maintainer authorization (3 failed dispatch attempts; role deviation recorded for FIX_SUMMARY). Implementation was lost once in the 2026-11-21→22 /tmp wipe and redone from the same verified design; commits landed immediately this time.

## FILES_TOUCHED
- crawler/state.py:1-17 (imports/logger), :44-79 (corrupt-quarantine load), :86-116 (_atomic_write_json + save_state)
- scripts/check_updates.py:16-21 (os/tempfile imports), :97-121 (_atomic_write_json helper), report write site (now `_atomic_write_json(args.out, report)`)
- tests/test_fix_stage2_state.py:1-119 (new)

## FIXES_APPLIED
- MED-13 (state) → atomic save + corrupt quarantine + fresh-start recovery.
- MED-13 extra (check_updates) → atomic updates.json; B's Stage-1 exit-contract untouched.

## TESTS_ADDED
- tests/test_fix_stage2_state.py:32 test_state_atomic_write
- tests/test_fix_stage2_state.py:63 test_state_corrupt_recovery
- tests/test_fix_stage2_state.py:87 test_updates_json_atomic_write

## TESTS_RUN (before→after)
- Pre-fix base 34ff7fa: 46 passed; test file alone → 3 failed (AttributeError ×2, JSONDecodeError hard crash) — captured pre-reboot 2026-11-21 and re-reproduced post-reboot before applying fixes.
- Post-fix: 49 passed (46 + 3), 0 skipped, 0 xfail. ruff: 5 errors, all baseline-rule-identical (state UP037/UP045, check_updates I001+BLE001×2) — zero new.

## VERIFIER_COMMANDS
- ~/.abadis-fix-venv/bin/pytest -q tests/test_fix_stage2_state.py → 3 passed
- ~/.abadis-fix-venv/bin/pytest -q → 49 passed
- grep -n '_atomic_write_json\|JSONDecodeError' crawler/state.py scripts/check_updates.py → expected sites

## DEVIATIONS
- Orchestrator-implemented (authorized); redone after the /tmp wipe (no code had been committed pre-wipe — process lesson recorded).
- test file name test_fix_stage2_state.py (not ...f.py) per orchestrator split; F-db uses test_fix_stage2_fdb.py; combined F coverage = 6 tests as briefed.

## NEW_FINDINGS
- None on owned files.

## BLOCKED_FOR_HUMAN
- None.

### G

# 执行者 — run 40050214 participant 2

No stage-1 report files exist anywhere in the repo history, so I'm leaving `SUBAGENT_G_REPORT.md` untracked at the worktree root, matching that convention. Sub-Agent G work is complete.

## 做了什么

Branch `fix/stage-2-g`（基于 34ff7fa），3 个增量 commit，全部只触碰 owned 文件：

1. **MED-05** (`4452f2a`) — `scripts/validate_csv.py`：位置参数改为 `csv_paths`（nargs="+"）；新增 `--cross-file`：per-file 校验全部通过后做累计 `(word_canonical, source_key)` 扫描，报告**两处** `path:line`（`first_seen` 按 file index 判跨文件），exit 0/1；不带 flag 走 `_run_per_file`，行为不变；`--strict` 为 no-op，`--help` 明确说明。
2. **LOW-11** (`928e563`) — 两处 CSV 读取（`validate()` :47、cross-file 扫描 :119）改 `utf-8-sig`。
3. **Workflow** (`470b17a`) — `.github/workflows/validate-pr.yml:57-66` 新增 advisory 步骤跑 `python base/scripts/validate_csv.py data/raw/*.csv --cross-file`，`continue-on-error: true` + 要求的注释原样在 :63；复用 D 的 base-ref checkout，未改任何既有步骤。
4. `tests/test_fix_stage2_g.py` — 恰好 4 个测试，全部 tests-first，docstring 均以 `repro-verified:` 开头；报告在 `SUBAGENT_G_REPORT.md`。

## 验证了什么（实际运行）

- **测试先行 RED**：修前 argparse `error: unrecognized arguments` exit 2（3 个 MED-05 测试）；BOM 文件 `Missing columns: ['word_canonical']` exit 1 → 修复后 4/4 green。
- **Done criteria**：`pytest -q` → **50 passed, 0 skipped, 0 xfail**；ruff 两个 owned 文件 All checks passed；`actionlint` exit 0。
- **真实数据**：`validate_csv.py data/raw/*.csv --cross-file` → exit 1，报 **146** 个跨文件重复（20 条 + "and 126 more"），15 个文件各自 `OK`；`merge_and_build.py`（输出重定向 /tmp，worktree 保持干净）→ **"146 skipped (duplicate)" / `"defs_skipped": 146`。146 vs 146，无差异**——原因可观察：15 个文件 per-file 全过，所以 merge 跳过的每个重复都是跨文件重复。

## 没验证什么

- **GitHub Actions 端到端**：workflow 步骤只过了 actionlint 和 shell 语义推演（`data/raw/*.csv` 相对 worktree 展开、base-ref 校验器可读），未在真实 runner 上运行。
- `--no-strict` 与 `--cross-file` 组合、非正常输入（空文件列表不存在、目录作为参数）未测——不在 assigned 测试范围。
- 记录在案的偏差：我自己的 BOM 测试首版用了两文件同内容（合法地构成跨文件重复），是我的测试设计错误而非 fix 缺陷，已改为不同 key 并 amend 未推送的 commit（d6ae7a0→928e563）。DEVIATIONS / NEW_FINDINGS / BLOCKED_FOR_HUMAN 均为空。
