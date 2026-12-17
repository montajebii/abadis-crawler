"""Regression tests for audit stage 2, subagent G (csv cross-file validation).

Every test docstring starts with `repro-verified:` — the observed failure of
the unfixed code (scripts/validate_csv.py @34ff7fa: one positional csv_path,
no --cross-file/--strict flags, encoding="utf-8"), captured before any fix
was applied. Tests drive the real CLI via subprocess so exit codes and
stdout are verified end-to-end.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
VALIDATOR = REPO_ROOT / "scripts" / "validate_csv.py"

HEADER = (
    "word_canonical,word_display,word_pronunciation,word_english_mean,"
    "source_key,source_title,definition_text"
)


def _row(word: str) -> str:
    return f"{word},{word},pron,water,dehkhoda,دهخدا,ماء"


def _write(path: Path, rows: list[str], bom: bool = False) -> None:
    text = HEADER + "\n" + "".join(r + "\n" for r in rows)
    if bom:
        path.write_bytes(text.encode("utf-8-sig"))
    else:
        path.write_bytes(text.encode("utf-8"))


def _run_validator(*argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(VALIDATOR), *argv],
        capture_output=True,
        text=True,
        check=False,
    )


def test_cross_file_clean(tmp_path):
    """repro-verified: pre-fix `validate_csv.py a.csv b.csv --cross-file` exited 2 with
    argparse "error: unrecognized arguments: b.csv --cross-file" (one positional only).

    Two files with disjoint (word_canonical, source_key) sets must pass: exit 0.
    """
    a = tmp_path / "alpha.csv"
    b = tmp_path / "beta.csv"
    _write(a, [_row("آب")])
    _write(b, [_row("آسمان")])
    proc = _run_validator(str(a), str(b), "--cross-file")
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_cross_file_dup(tmp_path):
    """repro-verified: pre-fix `validate_csv.py a.csv b.csv --cross-file` exited 2 with
    argparse "error: unrecognized arguments: b.csv --cross-file" (one positional only).

    The same (word_canonical, source_key) row in two files must fail with exit 1 and
    report the path:line of BOTH occurrences.
    """
    a = tmp_path / "alpha.csv"
    b = tmp_path / "beta.csv"
    _write(a, [_row("آب")])
    _write(b, [_row("آب")])
    proc = _run_validator(str(a), str(b), "--cross-file")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "Cross-file duplicate" in proc.stdout
    assert f"{a}:2" in proc.stdout
    assert f"{b}:2" in proc.stdout


def test_cross_file_flag_absent_preserves_behavior(tmp_path):
    """repro-verified: pre-fix `validate_csv.py internal.csv` -> "FAIL: internal.csv" /
    "Line 3: duplicate key ('آب', 'dehkhoda')", exit 1; pre-fix multi-file argv exited 2
    on argparse, so no cross-file logic could have run.

    Without --cross-file the CLI must behave exactly as today: per-file validation
    only; an in-file duplicate still fails with the same message; duplicates across
    separately-passed files are NOT reported and the exit code stays 0.
    """
    internal = tmp_path / "internal.csv"
    _write(internal, [_row("آب"), _row("آب")])
    proc = _run_validator(str(internal))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert f"FAIL: {internal}" in proc.stdout
    assert "Line 3: duplicate key ('آب', 'dehkhoda')" in proc.stdout

    a = tmp_path / "gamma.csv"
    b = tmp_path / "delta.csv"
    _write(a, [_row("آتش")])
    _write(b, [_row("آتش")])
    proc2 = _run_validator(str(a), str(b))
    assert proc2.returncode == 0, proc2.stdout + proc2.stderr
    assert "cross-file" not in proc2.stdout.lower()


def test_bom_tolerant_read(tmp_path):
    """repro-verified: pre-fix `validate_csv.py bom.csv` (utf-8-sig export) -> "FAIL:
    bom.csv" / "Missing columns: ['word_canonical']", exit 1 (BOM glued to the first
    header name, encoding="utf-8").

    A CSV written with a UTF-8 BOM must validate identically to the same content
    without a BOM: both per-file validation and the --cross-file scan exit 0.
    """
    bom = tmp_path / "bom.csv"
    plain = tmp_path / "plain.csv"
    _write(bom, [_row("آب")], bom=True)
    _write(plain, [_row("آب")], bom=False)

    proc_bom = _run_validator(str(bom))
    assert proc_bom.returncode == 0, proc_bom.stdout + proc_bom.stderr
    assert f"OK: {bom}" in proc_bom.stdout
    assert "Missing columns" not in proc_bom.stdout

    proc_plain = _run_validator(str(plain))
    assert proc_plain.returncode == 0, proc_plain.stdout + proc_plain.stderr

    # The BOM-tolerant read must hold on the cross-file path too, where the
    # duplicate scan opens each file a second time. The two files carry
    # different keys so only the BOM handling is under test here (identical
    # content in two files would legitimately be a cross-file duplicate).
    other = tmp_path / "other.csv"
    _write(other, [_row("آسمان")], bom=False)
    proc_cross = _run_validator(str(bom), str(other), "--cross-file")
    assert proc_cross.returncode == 0, proc_cross.stdout + proc_cross.stderr
    assert "no cross-file duplicates" in proc_cross.stdout


def test_header_only_file_passes(tmp_path):
    """repro-verified: on the post-dedup tree (fix/stage-3-h @31bfa6a) the 7
    header-only files produced by the HIGH-03 cleanup made validate_csv.py
    fail with 'CSV has no data rows' (pre-existing check, validate_csv.py:76),
    so the Stage-3 strict gate could never exit 0. Contract per the dedup
    brief: header-only files are valid. Evidence captured via the strict gate
    before this change: exit 1 with 7 FAIL lines.
    """
    header_only = tmp_path / "header_only.csv"
    header_only.write_bytes((HEADER + "\n").encode("utf-8"))

    ok_proc = _run_validator(str(header_only))
    assert ok_proc.returncode == 0, ok_proc.stdout + ok_proc.stderr

    # Cross-file scan also tolerates a header-only file among inputs.
    one_row = tmp_path / "one_row.csv"
    _write(one_row, [_row("آب")])
    cross = _run_validator(str(header_only), str(one_row), "--cross-file")
    assert cross.returncode == 0, cross.stdout + cross.stderr
