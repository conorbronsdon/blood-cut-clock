#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
case "$(blood --version)" in
    "blood 0.0.20"|"blood 0.0.20 "*) ;;
    *) echo "Use Blood 0.0.20" >&2; exit 2 ;;
esac
blood check
blood lint
blood test
blood build -o schedule
./schedule < cases.json | diff -u expected.txt -
echo '[]' | ./schedule | diff -u <(echo 'empty batch') -
status=0
output=$(./schedule <<<'[{' 2>/dev/null) || status=$?
if (( status != 1 )) || [[ -n "$output" ]]; then
    echo "Malformed JSON must fail without verdicts" >&2
    exit 1
fi
python3 test_schedule.py ./schedule
