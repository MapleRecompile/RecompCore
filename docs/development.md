# RecompCore developer guide

[Home](../README.md)

## Run the example and tests

You need Git, Python 3.11 or newer, and an activated Emscripten SDK. We tested with Emscripten 7.0.5. Run these commands in a macOS or Linux terminal.

**1. Get the code.** Skip this step if you are already in the RecompCore folder.

```sh
git clone https://github.com/MapleRecompile/RecompCore.git
cd RecompCore
```

**2. Set up the dependencies.** Run this once. The last command selects the version of recomp-kit that RecompCore expects.

```sh
python3 -m venv build/venv
. build/venv/bin/activate
python3 -m pip install -r requirements.txt
git clone --no-checkout https://github.com/veritr1x/recomp-kit.git vendor/recomp-kit
git -C vendor/recomp-kit checkout --detach 4a7da07447e59f02491484c17e4b35543f50f3dd
```

If you already have a clean copy of that revision, set `RECOMP_KIT_ROOT` to its absolute path and skip the two Git commands.

**3. Build the example and start a local server.**

```sh
python3 templates/minimal/build.py
python3 -m http.server 8080 --bind 127.0.0.1 --directory build/minimal
```

Open [the example](http://127.0.0.1:8080/) in your browser. Look for **35 + 7 = 42**. Press Ctrl+C in the terminal to stop the server.

### Optional checks

For the full test suite, install Node.js 22 or newer and Chrome. Set `CHROME` to the browser executable path if needed.

```sh
sh tests/check.sh
python3 tests/browser.py
```

## Connect ReBF2 or ReMaple

Run these from the Core checkout. For a fresh ReMaple checkout, run `python3 tools/s9/bootstrap.py wasm` from ReMaple first. Installation is offline. The consumer's tools/recompcore.rev names the exact commit to install. The installer refuses a dirty target. Use a full local Git clone with history containing that commit.

```sh
python3 tools/install.py ../Battlefield2_Recompile
python3 tools/install.py ../MapleStory_v083_Recompile
(cd ../Battlefield2_Recompile && ./build.sh wasm)
(cd ../MapleStory_v083_Recompile && ./build.sh wasm)
python3 tests/consumers.py ../Battlefield2_Recompile ../MapleStory_v083_Recompile
```

- Both projects retain their source-only fallback if third_party/RecompCore is absent. If present, the loader checks HEAD and rejects local changes. For deliberate development overrides, export RECOMP_CORE_ROOT as the absolute path to this checkout. Unset it for release tests.
- ReBF2 ordinary builds use the verified snapshot. Its maintenance tools need the pinned kit in tools/vendor/recomp-kit or RECOMP_KIT_ROOT and Python packages in requirements.txt. BF2_VENDOR and BF2_ZLIB remain available. The default zlib source comes from the tracked snapshot.
- ReMaple keeps its existing zlib checks and bootstrap. The Wasm CMake path and bootstrap use the same kit. No native build is required.
- Add --staged to the consumer tests only when the locked ReMaple DLLs and prior entry-audit fixtures exist. The recovery test modifies an in-memory set only.
- For a release, commit changes to Core first. Update the consumer lock, run the installer, verify the generated JS blocks, rerun both builds and commit only matching consumer changes. Roll back the consumer changes and pin together and reinstall the old revision. No remote is required.

## Ownership and tests

| Code | Contract |
|---|---|
| recompcore/dependencies.py, runtime.py | Check upstream revision and canonical x86 header before compiler specialization. CPU and memory semantics are provided by the pinned upstream. |
| pe.py, translate.py | Validate image addresses, HIGHLOW relocations and exact instruction boundaries. The project owns addresses, target selection and exception policies. |
| entries.py, sections.py | Check section ownership, instruction evidence and linked entry sets. Recover missing owners, follow direct transfers and report affected units. Project adapters still own writing and linking. |
| optimize.py | Lower validated terminal calls, cluster profile edges and select repeated hints. Use consumer-specific flags for chaining, cache and A/B tests. |
| web/ | Win32, CRT, wait state, WebGPU row layout and upload staging, input, PCM, resource chunks and stream reads. Browser projects retain standalone generated blocks for offline packaging. |

`python3 tools/sync_web.py PATH...` checks marked blocks. Use --write to regenerate after reviewing a core change. Keep the standalone fallback and the project's source checks in sync. For changes to a reviewed host, examine the diff and rerun that project's host checks before updating the affected digests.

## Measurement

`node tools/baseline.mjs BF_ROOT MAPLE_ROOT` reports module digests, sizes and import/export names. For timing, use `python3 tools/compare_runs.py before.json after.json`. Each JSON object has matching scenario and environment identifiers and a runs array. Each run contains frame_ms (frame duration array after warmup), startup_ms, peak_bytes and wasm_bytes. Record five or more runs per variant with at least 120 seconds of measured frames per run. Keep hardware, browser, camera, resolution and cache state fixed. Synthetic unit test timings never count as performance evidence.

## Source and limitations

Upstream [recomp-kit](https://github.com/veritr1x/recomp-kit) is an external dependency. See its LICENSE and NOTICE. The adapters derive from the two local projects listed in docs/baselines. This repository does not redistribute game content, translation snapshots, user data or test captures. See the [project plan](plan/RecompCore-Wasm-Plan.md) for open acceptance work.

## License

Copyright © 2026 RecompCore contributors.

RecompCore is free software licensed under the [GNU Affero General Public License, version 3 only](../LICENSE) (`AGPL-3.0-only`), without warranty.

If you modify RecompCore and users interact with your modified version remotely over a network, offer those users access to its corresponding source as required by section 13. When distributing binaries, provide corresponding source in accordance with section 6.

Third-party components retain their own notices and license terms. See [Third-party notices](../THIRD_PARTY_NOTICES.md). This license grants no rights to third-party applications, games or assets supplied as inputs.
