#!/usr/bin/env bash
# ASCI launcher for macOS / Linux: sets up anything missing, checks, starts, prints links.
# Extra options pass through, e.g.  ./start.sh --open   or   ./start.sh --check
cd "$(dirname "$0")" || exit 1
for candidate in python3.12 python3.13 python3.11 python3; do
  if command -v "$candidate" >/dev/null 2>&1 && \
     "$candidate" -c 'import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] else 1)' 2>/dev/null; then
    exec "$candidate" start.py "$@"
  fi
done
echo "[FAIL] Python 3.11 or newer was not found. Install Python 3.12 from https://www.python.org/downloads/"
exit 1
