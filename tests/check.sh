#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s tests
sh tests/cpu.sh
python3 templates/minimal/build.py
for file in tests/*.mjs; do node "$file"; done
