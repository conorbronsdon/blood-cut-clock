#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
case "$(blood --version)" in
  "blood 0.0.20"|"blood 0.0.20 "*) ;;
  *) echo "Use Blood 0.0.20 with its matching std-store" >&2; exit 1 ;;
esac
blood check
blood lint
blood build -o timeline
python3 -m unittest -v test_timeline
python3 -m unittest -v test_bench
python3 bench.py --count 30 --warmup 0 --repeats 1
