#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -m unittest -v test_podcast_mcp_core
for package in audio caption clip podcast sponsor; do
  (cd "../validators/$package" && blood build -o check)
done
python3 probe.py
