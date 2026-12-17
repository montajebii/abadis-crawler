#!/usr/bin/env bash
# Run one crawl batch and drop the resulting CSV into data/raw/.
# Usage: ./scripts/termux/run.sh [max_words]
set -euo pipefail

# Single-instance guard: fail fast if another crawl is already running.
# (flock comes from util-linux; install.sh warns when it is missing.)
if ! exec 200>/tmp/abadis-crawler.lock; then
  echo "ERROR: cannot open /tmp/abadis-crawler.lock" >&2
  exit 1
fi
flock -n 200 || { echo "already running"; exit 1; }

cd "$(dirname "$0")/../.."

# cron entry appends to logs/cron.log; make sure the dir exists
mkdir -p logs

# shellcheck disable=SC1091
source .venv/bin/activate

# Load device id from .env (or env var)
if [ -z "${DEVICE_ID:-}" ] && [ -f .env ]; then
  DEVICE_ID=$(grep '^DEVICE_ID=' .env | cut -d= -f2- | tr -d '"' | tr -d "'")
fi
if [ -z "${DEVICE_ID:-}" ]; then
  echo "ERROR: DEVICE_ID is not set (run install.sh first)" >&2
  exit 1
fi

MAX_WORDS="${1:-${MAX_WORDS_PER_RUN:-100}}"

echo "==> Crawling (device=${DEVICE_ID:0:8}, max_words=${MAX_WORDS})"

# Remove any stale output.csv from a previous run so we never copy old data
rm -f output.csv

# Capture the exit code without tripping set -e; the CSV copy below still runs
# on failure so partial output is never lost.
EXIT_CODE=0
timeout 3600 python -m crawler --max-words "$MAX_WORDS" || EXIT_CODE=$?

if [ -f output.csv ] && [ "$(wc -l < output.csv)" -gt 1 ]; then
  ts="$(date -u +%Y%m%d_%H%M%S)"
  dest="data/raw/${DEVICE_ID:0:8}_${ts}.csv"
  cp output.csv "$dest"
  echo ""
  echo "✅ CSV saved: $dest ($(wc -l < output.csv) lines)"
  echo ""
  echo "Submit with: ./scripts/termux/submit.sh"
else
  echo "WARN: output.csv is empty or missing; nothing to submit" >&2
fi

exit $EXIT_CODE
