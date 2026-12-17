"""Daily check: new dictionaries + sentinel fingerprint changes.

Exit contract: 0 = clean run, 2 = detected updates (dictionary add/remove),
3 = any fetch/parse error (error takes precedence over updates). Consumed by
.github/workflows/check-updates.yml; the workflow change ships in Sub-Agent D.

Detection scope (G-04): "detected_updates" is DETECTED only from dictionary
add/remove vs config/dictionaries.json. Sentinel page fingerprints are
RECORDED observationally - per-page hashes/counters land in report["samples"]
for later diffing elsewhere; this script does not diff them itself.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crawler.discovery import parse_footerlinks, parse_word_list_page
from crawler.fingerprint import compute_fingerprint, sentinel_pages

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def fetch(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")



def _atomic_write_json(path: Path, data: dict) -> bool:
    """Write JSON atomically: tmpfile in the target directory, fsync, replace.

    Same pattern as metrics._atomic_write_json [MED-13]; keeps a crash from
    destroying the previous report. Returns True on success.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=path.parent, prefix=path.name + ".tmp-", suffix=".json"
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return True

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("data/updates.json"))
    ap.add_argument("--sample-dict", default="dehkhoda")
    ap.add_argument("--sample-letters", nargs="+", default=["ا", "ر", "ک"])
    args = ap.parse_args()

    report = {
        "dictionaries": {"current": [], "added": [], "removed": []},
        "samples": [],
        "detected_updates": False,
    }

    # ── 1) New / removed dictionaries ─────────────────────────
    try:
        html = fetch("https://abadis.ir/footerlinks/")
        current = sorted({link["slug"] for link in parse_footerlinks(html)})
        report["dictionaries"]["current"] = current

        config = json.loads(
            Path("config/dictionaries.json").read_text(encoding="utf-8")
        )
        configured = {d["slug"] for d in config["dictionaries"]}

        added = sorted(set(current) - configured)
        removed = sorted(configured - set(current))
        report["dictionaries"]["added"] = added
        report["dictionaries"]["removed"] = removed
        if added or removed:
            report["detected_updates"] = True
    except Exception as e:  # noqa: BLE001 - record any dictionary fetch/parse error in the report
        report["dictionaries"]["error"] = str(e)

    # ── 2) Sentinel fingerprints for a few (dict, letter) ─────
    # TODO(detection-scope): fingerprints are recorded only; diffing them against
    # saved baselines to detect changes is out of scope here (G-04).
    base = f"https://abadis.ir/{args.sample_dict}/"
    for letter in args.sample_letters:
        try:
            # page 1 to learn max_pages (HIGH-01: percent-encode the Persian letter)
            html1 = fetch(f"{base}?ch={quote(letter, safe='')}")
            _, max_pages = parse_word_list_page(html1)
            pages = sentinel_pages(max_pages)
            for page in pages:
                if page == 1:
                    html = html1
                else:
                    html = fetch(f"{base}?ch={quote(letter, safe='')}&pn={page}")
                fp = compute_fingerprint(html)
                report["samples"].append({
                    "dict": args.sample_dict,
                    "letter": letter,
                    "page": page,
                    "hash": fp.word_list_hash,
                    "count": fp.word_count,
                })
        except Exception as e:  # noqa: BLE001 - record any sentinel fetch/parse error in the report
            report["samples"].append({
                "dict": args.sample_dict,
                "letter": letter,
                "error": str(e),
            })

    _atomic_write_json(args.out, report)
    print(f"Wrote {args.out}")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    # HIGH-02 exit contract: error beats detected-updates beats clean.
    had_error = "error" in report["dictionaries"] or any(
        "error" in s for s in report["samples"]
    )
    if had_error:
        return 3
    if report["detected_updates"]:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
