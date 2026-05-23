#!/bin/bash
# Incremental crawler update — Linux/macOS
# Usage: bash crawler/update.sh
set -e
cd "$(dirname "$0")/.."
echo "=== KnowCarp Incremental Update ==="
echo "Started: $(date)"
python -m crawler.utils.launcher
echo "Finished: $(date)"
