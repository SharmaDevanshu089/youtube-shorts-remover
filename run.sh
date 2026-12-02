#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 yt_shorts_remover.py "$@"
