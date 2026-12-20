#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
kit=$(python3 -c 'from recompcore.dependencies import checked_kit;from recompcore.runtime import x86_header;k=checked_kit();x86_header(k/"runtime/x86.h");print(k)')
em++ -O2 -UNDEBUG -std=c++20 -I"$kit/runtime" tests/cpu.cpp -sENVIRONMENT=node -o "$tmp/cpu.js"
node "$tmp/cpu.js"
