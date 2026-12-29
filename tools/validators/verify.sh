#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
case "$(blood --version)" in
    "blood 0.0.20"|"blood 0.0.20 "*) ;;
    *) echo "Use Blood 0.0.20" >&2; exit 2 ;;
esac
if [[ $# == 0 ]]; then set -- caption clip podcast audio sponsor; fi
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
for name in "$@"; do
    case "$name" in
        caption|clip|podcast|audio|sponsor) ;;
        *) echo "Unknown validator" >&2; exit 2 ;;
    esac
    echo "$name"
    mkdir -p "$scratch/$name"
    cp "$name"/*.blood "$scratch/$name/"
    (
        cd "$scratch/$name"
        blood check
        blood lint
        blood build -o check
    )
    bin="$scratch/$name/check"
    "$bin" < "$name/cases.json" | diff -u "$name/expected.txt" -
    echo '[]' | "$bin" | diff -u <(echo 'empty batch') -
    status=0
    "$bin" >"$scratch/stdout" 2>"$scratch/stderr" <<<'[{' || status=$?
    if (( status == 0 || status >= 128 )) || [[ -s "$scratch/stdout" ]]; then
        echo "Expected a clean decode error with no verdicts, got status $status" >&2
        exit 1
    fi
done
