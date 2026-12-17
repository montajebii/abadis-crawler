"""Validate CSV file(s) against the expected schema.

By default each file is validated independently (schema, allowed source
keys, in-file duplicate keys). With --cross-file, after every file passes
its own checks, a cumulative scan reports (word_canonical, source_key)
duplicates that span different files.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

REQUIRED_COLUMNS = [
    "word_canonical",
    "word_display",
    "word_pronunciation",
    "word_english_mean",
    "source_key",
    "source_title",
    "definition_text",
]

# Anything not in this set is accepted if it starts with "custom_",
# so future abadis additions don't silently get dropped. Add new
# stable keys here once we've decided on a canonical name.
KNOWN_SOURCE_KEYS = {
    "dehkhoda", "moeen", "amid", "parsi", "farhang", "idiom",
    "wikiislamic", "wiki", "wikifree", "wikiuser", "name",
    "proverb", "crossword", "wikiquote", "english",
    "parsi_synonyms", "parsi_antonyms",
    "idiom_mazani", "idiom_gilaki", "idiom_luri", "idiom_kordi",
    "idiom_bakhtiari", "fatoar", "artofa", "fatoen", "entofa",
}


def _is_allowed_source_key(source: str) -> bool:
    return source in KNOWN_SOURCE_KEYS or source.startswith("custom_")


def validate(path: Path, strict: bool = True) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if not path.exists():
        return False, [f"File not found: {path}"]

    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            return False, ["Empty CSV or no header"]

        missing = [c for c in REQUIRED_COLUMNS if c not in reader.fieldnames]
        if missing:
            return False, [f"Missing columns: {missing}"]

        seen: set[tuple[str, str]] = set()
        row_count = 0
        for i, row in enumerate(reader, start=2):
            row_count += 1
            canon = (row.get("word_canonical") or "").strip()
            source = (row.get("source_key") or "").strip()
            if not canon:
                errors.append(f"Line {i}: empty word_canonical")
                continue
            if not source:
                errors.append(f"Line {i}: empty source_key")
                continue
            if strict and not _is_allowed_source_key(source):
                errors.append(f"Line {i}: unknown source_key '{source}'")
            key = (canon, source)
            if key in seen:
                errors.append(f"Line {i}: duplicate key {key}")
            seen.add(key)

        # Header-only files are legitimate after dedup [HIGH-03]: the
        # cleanup contract keeps every file (even if all its rows were
        # duplicates), so a zero-data-row file must not fail validation.

    return len(errors) == 0, errors


def _print_file_result(path: Path, ok: bool, errors: list[str]) -> bool:
    """Print one file's per-file validation result; True if it failed."""
    if ok:
        print(f"OK: {path}")
        return False
    print(f"FAIL: {path}")
    for e in errors[:20]:
        print(f"  - {e}")
    if len(errors) > 20:
        print(f"  ... and {len(errors) - 20} more")
    return True


def _run_per_file(paths: list[Path], strict: bool) -> int:
    failed = False
    for path in paths:
        ok, errors = validate(path, strict=strict)
        failed = _print_file_result(path, ok, errors) or failed
    return 1 if failed else 0


def _run_cross_file(paths: list[Path], strict: bool) -> int:
    # Per-file validation first: rows from a file that fails its own checks
    # (bad schema, in-file duplicates) carry no trustworthy keys, so the
    # cross-file scan only runs once every file is individually clean.
    failed = False
    for path in paths:
        ok, errors = validate(path, strict=strict)
        failed = _print_file_result(path, ok, errors) or failed
    if failed:
        return 1

    # first_seen maps key -> (file argument index, path, line) of its first
    # occurrence; a later occurrence in a different file argument is a
    # cross-file duplicate.
    first_seen: dict[tuple[str, str], tuple[int, Path, int]] = {}
    dups: list[str] = []
    for file_index, path in enumerate(paths):
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for line, row in enumerate(reader, start=2):
                canon = (row.get("word_canonical") or "").strip()
                source = (row.get("source_key") or "").strip()
                if not canon or not source:
                    continue
                key = (canon, source)
                if key in first_seen:
                    first_index, first_path, first_line = first_seen[key]
                    if first_index != file_index:
                        dups.append(
                            f"Cross-file duplicate key {key}: "
                            f"{first_path}:{first_line} and {path}:{line}"
                        )
                else:
                    first_seen[key] = (file_index, path, line)

    if not dups:
        print(f"OK: no cross-file duplicates across {len(paths)} file(s)")
        return 0

    print(f"FAIL: {len(dups)} cross-file duplicate(s) across {len(paths)} file(s)")
    for e in dups[:20]:
        print(f"  - {e}")
    if len(dups) > 20:
        print(f"  ... and {len(dups) - 20} more")
    return 1


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Validate CSV file(s) against the expected schema."
    )
    ap.add_argument("csv_paths", type=Path, nargs="+", metavar="csv_path",
                    help="CSV file(s) to validate")
    ap.add_argument("--cross-file", action="store_true",
                    help="After per-file validation succeeds, also report "
                         "(word_canonical, source_key) duplicates spanning "
                         "different files")
    ap.add_argument("--strict", action="store_true",
                    help="No-op: strict validation is already the default; "
                         "this flag exists only for command compatibility")
    ap.add_argument("--no-strict", action="store_true",
                    help="Allow unknown source_key values")
    args = ap.parse_args()

    if args.cross_file:
        return _run_cross_file(args.csv_paths, strict=not args.no_strict)
    return _run_per_file(args.csv_paths, strict=not args.no_strict)


if __name__ == "__main__":
    sys.exit(main())
