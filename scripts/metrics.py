"""Report crawl coverage from a SQLite database."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path


def build_report(db_path: Path) -> dict:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row

    per_letter = {
        r["letter"]: r["cnt"]
        for r in conn.execute(
            "SELECT substr(canonical,1,1) AS letter, COUNT(*) AS cnt "
            "FROM words GROUP BY letter ORDER BY letter"
        ).fetchall()
    }
    per_source = {
        r["source_key"]: r["cnt"]
        for r in conn.execute(
            "SELECT source_key, COUNT(*) AS cnt "
            "FROM definitions GROUP BY source_key ORDER BY cnt DESC"
        ).fetchall()
    }
    total_words = conn.execute("SELECT COUNT(*) FROM words").fetchone()[0]
    total_defs = conn.execute("SELECT COUNT(*) FROM definitions").fetchone()[0]
    conn.close()

    return {
        "total_words": total_words,
        "total_definitions": total_defs,
        "per_letter": per_letter,
        "per_source": per_source,
    }


def print_report(report: dict) -> None:
    print(f"Total words: {report['total_words']}")
    print(f"Total definitions: {report['total_definitions']}")
    print()
    print("Coverage per letter (least covered first):")
    sorted_letters = sorted(report["per_letter"].items(), key=lambda kv: kv[1])
    for letter, cnt in sorted_letters:
        print(f"  {letter}: {cnt}")
    print()
    print("Definitions per source:")
    for src, cnt in report["per_source"].items():
        print(f"  {src}: {cnt}")


def _atomic_write_json(path: Path, data: dict) -> None:
    """Write JSON atomically: tmp file in the target dir, fsync, then os.replace (MED-13)."""
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp"
    )
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():  # success already moved tmp; unlink only on failure
            tmp.unlink()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=Path("abadis.db"))
    ap.add_argument("--json", type=Path, default=None,
                    help="Write JSON report to this path")
    args = ap.parse_args()

    if not args.db.exists():
        print(f"DB not found: {args.db}", file=sys.stderr)
        return 1

    report = build_report(args.db)
    print_report(report)

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(args.json, report)
        print(f"\nWrote {args.json}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
