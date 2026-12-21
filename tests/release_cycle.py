"""Reopen a single promoted game build and rehearse rollback on a private copy."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recompcore.candidate import active_candidate, switch_release
from recompcore.release import digest


def check(project, releases):
    bf = (project/'tools/bf_routes.py').is_file()
    tools = project/'tools' if bf else project/'tools/s6'
    sys.path.insert(0, str(tools))
    if bf:
        from bf_routes import ROUTES
        wasm = 'web/bf2fx.wasm'
        original = project/'build'/wasm
    else:
        from maple_routes import ROUTES
        wasm = 'v083-startup.wasm'
        original = project/'build/wasm/bin'/wasm
    original_hash = digest(original)
    current, entries = active_candidate(releases, original, wasm)
    if not entries:
        raise ValueError('no verified build')
    build = digest(current)
    saved = releases/('release-'+build)
    record = json.loads((saved/'verified.json').read_text())
    if record['previous'] is not None or record['scenes'] != {k:len(v) for k,v in ROUTES.items()}:
        raise ValueError('expected a complete first promotion')
    for name, states in ROUTES.items():
        if [frame['state'] for frame in record['frames'][name]] != states*2:
            raise ValueError('wrong cold/reload route: '+name)

    with tempfile.TemporaryDirectory(prefix='release-cycle-') as d:
        root = Path(d).resolve()
        copy = root/saved.name
        shutil.copytree(saved, copy, symlinks=True)
        (root/'current').symlink_to(copy.name)
        def active():
            path, pcs = active_candidate(root, original, wasm)
            return digest(path), pcs
        def switch(expected, restore=None):
            return switch_release(root, original, wasm, expected, restore=restore)

        assert active() == (build, entries)
        try:
            switch(original_hash)
        except ValueError as error:
            if str(error) != 'stale active build':
                raise
        else:
            raise AssertionError('accepted stale rollback')
        assert active() == (build, entries)
        switch(build)
        assert active() == (original_hash, [])
        # Damage only the copied candidate. A refused restore must leave the
        # original selected. Keep its byte-for-byte manifest for the next try.
        manifest = copy/'candidate.json'
        data = manifest.read_bytes()
        manifest.write_bytes(data+b' ')
        try:
            switch(original_hash, build)
        except ValueError:
            pass
        else:
            raise AssertionError('restored changed bytes')
        assert active() == (original_hash, [])
        manifest.write_bytes(data)
        switch(original_hash, build)
        assert active() == (build, entries)
    assert active_candidate(releases, original, wasm) == (current, entries)
    assert digest(original) == original_hash
    print(json.dumps({key:record[key] for key in ('source_build','build','entries','scenes','frames')},
                     sort_keys=True, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('releases', type=Path)
    args = parser.parse_args()
    check(args.project.resolve(strict=True), args.releases.resolve(strict=True))
