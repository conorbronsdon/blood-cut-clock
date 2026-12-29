#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
case "$(blood --version)" in
    "blood 0.0.20"|"blood 0.0.20 "*) ;;
    *) echo "Use Blood 0.0.20" >&2; exit 2 ;;
esac
python3 -m unittest discover -v
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
for name in caption audio podcast; do
    mkdir "$scratch/$name"
    cp ../validators/"$name"/*.blood "$scratch/$name/"
    (cd "$scratch/$name" && blood build -o check)
done
python3 integration.py "$scratch"
