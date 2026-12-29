#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
case "$(blood --version)" in
  "blood 0.0.20"|"blood 0.0.20 "*) ;;
  *) echo "Use Blood 0.0.20 with its matching std-store" >&2; exit 1 ;;
esac
blood check
blood lint
blood test
blood build -o cut-clock
./cut-clock < example.json | diff -u example.txt -
./cut-clock joins < joins.json | diff -u joins.txt -
python3 -m unittest -v test_clock test_joins
(cd tools/episode && python3 -m unittest -v test_episode)
