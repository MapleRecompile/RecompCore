#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s tests
sh tests/cpu.sh
python3 templates/minimal/build.py
# Consumer launchers need an installed project, linked guest or input from
# their Python driver. Check their syntax here and run them via those drivers.
for file in tests/*.mjs; do
    case "${file##*/}" in
        allocator_paths.mjs|com_lifetime.mjs|com_queue.mjs|crt_refusal.mjs|graphics_dispatch.mjs|\
        registry_dispatch.mjs|release_exports.mjs|stream_errors.mjs|string_edges.mjs|string_errors.mjs|\
        thread_notifications.mjs|token_dispatch.mjs|vc7_boundaries.mjs|vc7_contention.mjs|vc7_unwind.mjs|\
        worker_boundary.mjs|gdi_parity.mjs|text_parity.mjs|variant_parity.mjs)
            node --check "$file" ;;
        *) node "$file" ;;
    esac
done
