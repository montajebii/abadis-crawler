# FIX_SUMMARY.md — abadis-crawler 修复阶段汇总

**Umbrella 分支**：`fix/audit-remediation` @ `2221f46`（基线 `main` @ `5fe16ce`，共 **57 个提交**：45 个修复/测试/文档提交 + 11 个 `--no-ff` 合并提交 + 1 个 housekeeping）。**未 push、未开 PR、`main` 未被改动。**
**验证基线**：修复前 pytest 35 passed / ruff 85 errors / 146 跨文件重复 / 构建 93+181 且 sha256 不定；修复后 pytest **61 passed**（0 skipped / 0 xfail）/ ruff **77**（−8）/ 跨文件重复 **0**（strict exit 0）/ 构建 **93+181 不变**且 **sha256 确定性**（跨 clone 实测一致 `faad5569…`）。

## 1. Stage 结果

| Stage | Sub-Agents | 分支 | Tests before → after | Gate |
|---|---|---|---|---|
| 1 | A (cli-config-safety), B (check-updates-watchdog), C (shell-scripts), D (workflows-and-docs) | fix/stage-1-{a,b,c,d} → 合并 4 | 35 → 46 | ✅ 全绿（pytest 46 / ruff 77 / actionlint 0 / shellcheck 0 / SHA 全锁定）；人工门 1 通过 |
| 2 | E (exporter-atomicity), F-db (db-reentrancy), F-state (state-atomicity), G (csv-cross-file) | fix/stage-2-{e,f-db,f-state,g} → 合并 4 | 46 → 60 | ✅ 全绿（146 互证 / sha256 两次构建一致 / 幂等三态 / ruff 77 / actionlint 0）；人工门 2 通过 |
| 3 | H (dedup-cleanup) | fix/stage-3-h → 合并 1 | 60 → 61 | ✅ 全绿（strict exit 0 / 93+181 不变 / data/raw 仅 csv 修改 / actionlint 0） |

H 首次尝试触发 BLOCKED_FOR_HUMAN（header-only 文件与 strict 校验冲突），经维护者默认裁决（选项 A：validator 容忍 header-only）后续作完成，+1 测试 → 61。

## 2. 逐修复结果

| Audit ID | 修复摘要 | 触及文件 | 回归测试 | Verifier |
|---|---|---|---|---|
| HIGH-01 | sentinel URL 波斯字母 `quote(letter, safe='')` ×2 | scripts/check_updates.py:77,84 | test_check_updates_quotes_persian | ✅ grep 2 命中；`quote('ا')=='%D8%A7'` |
| HIGH-02 | 退出码契约 0/2/3，3>2>0 | scripts/check_updates.py:106-115 | test_check_updates_exit_{0_clean,2_changes,3_error} | ✅ exit 3 repro-verified |
| HIGH-03 | 146 条字节级重复行清除（字典序最早文件名保留、全文件保表头）+ validator header-only 契约 + CI 硬门禁 | data/raw/*.csv (10 文件 −926 物理行)、scripts/validate_csv.py、.github/workflows/validate-pr.yml | test_header_only_file_passes | ✅ strict exit 0；merge 计数 93/181 不变 |
| HIGH-04 | exporter tmp→flush→fsync→os.replace→事务→epoch | crawler/exporter.py | test_export_writes_atomically、test_export_idempotent_after_crash | ✅ 注入失败：终文件不产生、tmp 清理、epoch 不动 |
| HIGH-05 | `--rescan` NameError：import transaction | crawler/cli.py:10 | test_rescan_smoke | ✅ grep 命中 cli.py:10,53 |
| HIGH-06 | run.sh `set -e` 下退出码捕获（`|| EXIT_CODE=$?`），copy 块无条件执行 | scripts/termux/run.sh | shellcheck + bash -n（shell-only 阶段） | ✅ shellcheck 0 |
| G-03 | exit-3 可见失败 + report.dictionaries 守卫 + issue 仅 exit 2 | .github/workflows/check-updates.yml | 静态（actionlint） | ✅ |
| G-04 | docstring 检测范围精确化 + TODO(detection-scope) | scripts/check_updates.py | 文档型（docstring 断言于 B 测试间接覆盖） | ✅ |
| MED-01 | DATA_SCHEMA 补 crawl_fingerprints + empty_retries（usage 归属自纠） | docs/DATA_SCHEMA.md | 静态 | ✅ |
| MED-03 | transaction() SAVEPOINT 可重入（ContextVar 深度；weakref 不可行） | crawler/db.py | test_transaction_reentrant、test_transaction_outer_rollback（双双 repro-verified OperationalError） | ✅ |
| MED-04 | schema.sql 列入 empty_retries（事实源）+ PRAGMA 幂等迁移 | db/schema.sql、crawler/db.py | test_init_schema_idempotent（三态） | ✅ 复验于 Stage 2 门禁 |
| MED-05 | validate_csv 多文件 CLI + `--cross-file` + no-op `--strict` | scripts/validate_csv.py | test_cross_file_{clean,dup,flag_absent_preserves_behavior} | ✅ 146 精确互证（55 键/146 冗余行/merge 146 skipped 三源一致） |
| MED-09 | 分页解析 isdecimal（`²` 不崩） | crawler/discovery.py:30,50 | test_discovery_isdecimal | ✅ |
| MED-13 | 原子写 ×3：metrics.py（B）、state.py + 损坏隔离恢复（F-state）、check_updates.py updates.json（门 1 追加） | scripts/metrics.py、crawler/state.py、scripts/check_updates.py | test_metrics_atomic_write、test_state_atomic_write、test_state_corrupt_recovery（JSONDecodeError 硬崩溃 repro-verified）、test_updates_json_atomic_write | ✅ |
| MED-17 | push-data.sh 删除 + README 指路 submit.sh（更安全默认） | scripts/termux/push-data.sh（删）、README.md | shellcheck | ✅ |
| MED-18 | submit.sh 从 fresh origin/main 建分支（restage 而非 cherry-pick） | scripts/termux/submit.sh | shellcheck + bash -n | ✅ |
| MED-19 | concurrency 组 data-commits ×2 + `git push \|\| true` → 显式 rebase-push | check-updates.yml、build-database.yml | 静态 | ✅ grep 2 命中 |
| MED-20 | 构建确定性：全部时间戳列显式 pin（words.first_seen_at、definitions.fetched_at；选项 (b) 文件名时间戳）+ DELETE/VACUUM/WAL + release SHA 锁定 + sha256 发布 | scripts/merge_and_build.py、.github/workflows/release-db.yml | test_merge_deterministic（1.2s 墙钟守卫） | ✅ 两次构建 + 跨 clone sha256 一致 |
| MED-21 | 全部 `uses:` 按 SHA 锁定（9 pin，git ls-remote 核验）+ validate-pr base-ref 校验器 | 3 workflows | 静态（grep @vN = 0） | ✅ |
| LOW-01 | .env.example 补 SHARD_COUNT=1 | .env.example | —（配置行） | ✅ |
| LOW-03 | schema.sql TODO 注释（约束不动） | db/schema.sql | —（注释） | ✅ |
| LOW-04 | extract_word_slug host 门（Clarification 实现：netloc=="" KEEP / abadis.ir KEEP / 其余 REJECT）+ 尾部数字段剥离 | crawler/discovery.py | test_discovery_rejects_foreign_host（独立第 6 测试） | ✅ |
| LOW-05 | 空 backoff_schedule → BackoffExhausted（复用既有异常） | crawler/throttle.py | test_throttle_empty_schedule | ✅ |
| LOW-06/07/08/10/11/12/13/14/15/16/18/19/20/21/22/23 | LOW-06/07/08/14/18 = DEFERRED（见 §3）；已修：LOW-10 removed_pages 日志、LOW-11 utf-8-sig（写 exporter + 读 validate_csv/merge）、LOW-12 空 letters 早退、LOW-13 logger setLevel、LOW-15 flock+timeout（flock 缺失经 install.sh 保证）、LOW-16 PROJECT_ROOT 清理（install.sh+run.sh）、LOW-19 分片公式文档、LOW-20 AIMD 表述、LOW-21 mkdir logs、LOW-22 PR 校验范围文档、LOW-23 mkdtemp+DEBUG 门控 | 见提交清单 | LOW-09 fingerprint sorted 序（first/last 与哈希载荷一致）、LOW-23、LOW-12 等各得 repro-verified 测试覆盖 | ✅ |
| LOW-09 | first/last word 按 sorted 序 | crawler/fingerprint.py:36-37 | test_fingerprint_first_last_match_sorted | ✅ |
| LOW-17 | pyproject 移除 pytest-asyncio ini ×2（插件不存在） | pyproject.toml | 静态（warning 消失：35+2w → 0w） | ✅ |

**未修的 LOW（LOW-02/06/07/08/14/18/24/25/26）** 见 §3；总计 **fixed 32 项**（7 HIGH 中 6、23 MED 中 15、26 LOW 中 11+1 部分），**deferred 12 项，blocked 0 项**。

## 3. DEFERRED（与主任务书一致，均需维护者决策）

- HIGH-07（source_key 双标题冲突）— 需上游映射决策。
- MED-02（amv-playwright vs termux-playwright）— 需 PyPI 核验后统一包名。
- MED-06/07（NFC/ZWNJ/tatweel/变音符号策略）— 数据规范决策。
- MED-08（parser 选择器脆弱性）— 与覆盖策略联动。
- MED-10 + LOW-14（UA 轮换死代码，成对）— 修或删需产品决策。
- MED-11（Retry-After/指数退避）— 行为变更需确认。
- MED-12（robots.txt 遵守）— 合规范围决策。
- MED-16（覆盖度提升）— 待修复稳定后跟进。
- MED-22（依赖上界/lockfile）— 发布流程决策。
- MED-23（config 字典 ↔ source_mapping 对齐）— 与 HIGH-07 联动。
- LOW-02（repomix-output.xml gitignore）— 维护者裁量。
- LOW-06（响应大小上限）/ LOW-07（progress-url scheme 限制）/ LOW-08（UA 池刷新）/ LOW-18（85 ruff 存量债务 → 现 77，其余为预存在）/ LOW-24/25/26（INFO 级）— 维持原判。

## 4. NEW_FINDINGS（子代理上报，未修，供下一轮审计）

- **data/updates.json 原子写缺口** — B 上报 → 已由维护者在门 1 指派 F-state 实施（MED-13 系列），已闭合。
- **pytest-asyncio>=0.23.0 仍声明于 pyproject [dev]** — D 上报；LOW-17 只清 ini。处置：cosmetic / post-release follow-up（维护者裁决）。
- **empty_retries 在 schema.sql 系有意注释、由 db.py _migrate 运行时添加** — D 核实非缺陷；MED-04 实施后 schema 已成为事实源。
- **workflow advisory 残留与过时注释** — H 上报 → Stage 3 收尾提交 00e876a 已闭合。
- **header-only × strict 校验冲突** — H 上报 BLOCKED_FOR_HUMAN → 维护者裁决选项 A，提交 29ed674 闭合。
- **`git commit -a` 在 worktree 混合暂存时会过度提交** — A 过程观察；建议未来子代理简报要求路径级 staging（流程改进项，非代码缺陷）。

## 5. 验证阶段应运行的命令

```bash
# HIGH-01/02: watchdog 编码与退出码
grep -n "quote(" scripts/check_updates.py                      # ≥2 处
python3 -c "from urllib.parse import quote; assert quote('ا') == '%D8%A7'"
~/.abadis-fix-venv/bin/pytest -q tests/test_fix_stage1_b.py    # 5 passed

# HIGH-03: 数据纯净度
python3 scripts/validate_csv.py data/raw/*.csv --cross-file --strict   # exit 0
python3 scripts/merge_and_build.py --db /tmp/verify.db
python3 -c "import sqlite3; c=sqlite3.connect('/tmp/verify.db'); print(c.execute('SELECT COUNT(*) FROM words').fetchone()[0], c.execute('SELECT COUNT(*) FROM definitions').fetchone()[0])"  # → 93 181
python3 - <<'EOF'   # 独立复核：跨文件冗余行 = 0
import csv, glob, collections
pairs = collections.Counter()
for p in sorted(glob.glob("data/raw/*.csv")):
    with open(p, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            k = ((r.get("word_canonical") or "").strip(), (r.get("source_key") or "").strip())
            if k[0]: pairs[k] += 1
print("redundant rows:", sum(v-1 for v in pairs.values() if v > 1))
EOF

# HIGH-04: 导出原子性
~/.abadis-fix-venv/bin/pytest -q tests/test_fix_stage2_e.py    # 4 passed

# HIGH-05: --rescan 不再 NameError
~/.abadis-fix-venv/bin/pytest -q tests/test_fix_stage1_a.py    # 6 passed

# HIGH-06: termux 退出码
~/.abadis-fix-venv/bin/shellcheck -x --severity=warning scripts/termux/*.sh   # exit 0

# MED-03/04: 事务重入 + 幂等迁移
~/.abadis-fix-venv/bin/pytest -q tests/test_fix_stage2_fdb.py  # 3 passed
python3 -c "import sqlite3,pathlib; c=sqlite3.connect(':memory:'); c.executescript(pathlib.Path('db/schema.sql').read_text()); print([r[1] for r in c.execute('PRAGMA table_info(crawl_pages)')])"  # 含 empty_retries

# MED-13: 原子写三处
~/.abadis-fix-venv/bin/pytest -q tests/test_fix_stage2_state.py tests/test_fix_stage1_b.py  # 3+5 passed

# MED-20: 构建确定性（跨 worktree 与跨 clone）
python3 scripts/merge_and_build.py --db /tmp/d1.db && python3 scripts/merge_and_build.py --db /tmp/d2.db
sha256sum /tmp/d1.db /tmp/d2.db    # 两行哈希一致

# MED-21: SHA 锁定
grep -nE 'uses: [a-z-]+/[a-z-]+@v[0-9]' .github/workflows/*.yml | wc -l   # 0
~/.abadis-fix-venv/bin/actionlint .github/workflows/*.yml                 # exit 0

# 全局
~/.abadis-fix-venv/bin/pytest -q      # 61 passed, 0 skipped, 0 xfail
~/.abadis-fix-venv/bin/ruff check .   # ≤77 errors（基线 85）
```

## 6. Umbrella 分支状态

- 分支 `fix/audit-remediation` @ `2221f46`；总提交 **57**（45 修复 + 11 合并 + 1 housekeeping）；`git log --oneline` 末 20 条：
  `2221f46` chore: untrack stage-3 report · `bb5e980` Merge stage-3-h · `00e876a` ci(validate-pr): hard gate · `29ed674` fix(validate-csv): header-only · `42605b3` chore(ci): blocking · `0e858bb` docs(report) · `31bfa6a` chore(data): remove 146 dups · `89f3626` Merge stage-2-g · `22659b8` Merge stage-2-f-state · `dc9787e` Merge stage-2-f-db · `54b94c2` Merge stage-2-e · `f236837` test(stage2-e) · `dadd2b5` ci(release-db) · `717be56` fix(merge-and-build): deterministic · `c204770` fix(exporter): atomic · `77b9de5` test(stage2-state) · `2df0189` fix(check-updates): atomic updates.json · `551cc8e` fix(state): atomic · `64b62e9` test(stage2-fdb) · `7625afa` fix(db): empty_retries
- 未合并的子代理分支：**无**（8 条 stage 分支全部 `--no-ff` 合并）。
- 报告归档：`.subagent-reports/`（A/B/C/D/E/FDB/FSTATE/G/H + 2 份 interim，git 树外）。

---

## 附：维护者应知的编排级事项（非代码缺陷）

1. **测试计数级联实测**：35 → 46（S1: A6+B5）→ 60（S2: E4+Fdb3+Fstate3+G4）→ 61（S3: H0+header-only 补测 1）——与核准级联的唯一偏差是末级 +1（header-only 契约测试），源于 H 的 BLOCKED 裁决，如维护者不认可可退回。
2. **venv 迁移（条件 [3] 触发器已执行）**：2026-11-22 系统 /tmp 清空（重启），工具链自 `/tmp/auditenv` 迁至 `~/.abadis-fix-venv`（版本对齐：pytest 9.2.0、ruff 0.17.6、shellcheck 0.11.0、actionlint 1.7.12 + 项目运行依赖 bs4/lxml/dotenv/fake-useragent）；全部 verifier 命令已切换并记于此文档。
3. **编排者亲自实施的角色偏离（经授权）**：Stage 2 的 E/F-db/F-state 在 3 轮派发失败（infra 级：execution_failed / deadline / 无回执）后由编排者实施；测试先行纪律与提交格式全程保持；G 与 H 仍为子代理完成。
4. **重启损失与重做**：F-state 首次实现未提交即损失，按原设计重做；E 的 repro-verified 测试文件重写（证据为重启前真实捕获 + 重启后复跑二次确认）；G 报告经运行回执存档恢复；F-db 报告按上下文重建（标注 orchestrator-implemented）。
5. **H 的 BLOCKED 裁决**：7 个 header-only 文件（去重必然产物）× 既有「零数据行判错」（原始 ETL 提交 5b4cd9c 引入，非本集群产物）冲突；按维护者默认（无回应时按判断）选 A：移除该判错（任务书明文 header-only 合法优先）+ 补 1 测试 + CI 步骤名/注释收尾。
6. **E 的待裁决退化路径**：`newest_input_timestamp` 对无时间戳文件名输入回落 `"1970-01-01 00:00:00"`（生产 data/raw 恒匹配模式，回落不触发）；如不接受可改硬失败（一行改动）。
7. **MED-17 删除分支已执行**：push-data.sh 已删（任务书预设的更安全默认）；如维护者希望保留请 revert `4c130fe`。
