#!/bin/sh
# Set up (first run) and open job-agent on macOS or Linux: sh start.sh
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then exec python3 start.py; fi
if command -v python >/dev/null 2>&1; then exec python start.py; fi
echo "job-agent needs Python 3.11 or newer: https://www.python.org/downloads/"
exit 1
