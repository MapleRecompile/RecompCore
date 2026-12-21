"""Collect controlled Worker stops from disposable consumer builds for S10."""
import argparse
from contextlib import redirect_stdout
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


def bf_stop(project):
    web = project/'build/web'
    with tempfile.TemporaryDirectory(prefix='bf-probe-') as folder:
        work = Path(folder)
        (work/'build').mkdir()
        (work/'tools').mkdir()
        (work/'tools/vendor').symlink_to(project/'tools/vendor')
        for path in (project/'tools').glob('*.mjs'):
            shutil.copyfile(path, work/'tools'/path.name)
        shutil.copytree(project/'web', work/'web')
        # Recreate PUSH EBP and enter the second instruction. The Worker
        # reports the actual dispatch failure, loaded module and guest seed.
        boot = work/'web/boot.mjs'
        text = boot.read_text()
        marker = 'w.enter(m.base+m.entry,sp)'
        if text.count(marker) != 1:
            raise ValueError('unexpected BF2 startup revision')
        boot.write_text(text.replace(marker, 'w.enter(0x401081,sp-4);put(sp-4,r[5]);put(sp+12,0)'))
        env = dict(os.environ, BF2_WEB_ROOT=str(web), BF2_D3DX='1', BF2_MAP_CACHE='0',
                   TMPDIR=folder, BF2_CORE_SEED='1', BF2_FUNCTIONAL='1', BF2_FRAMES='1',
                   BF2_TIMEOUT_MS='180000')
        result = subprocess.run(['node','tools/browser.mjs','--entry-diagnostics'],
                                env=env, cwd=work, capture_output=True, text=True, timeout=220)
        report = json.loads(result.stdout)
        if report.get('error') or not report.get('records'):
            raise RuntimeError(report.get('error') or result.stderr[-500:])
        fault = report['records'][-1]
        with (web/'bf2fx.wasm').open('rb') as stream:
            build = hashlib.file_digest(stream,'sha256').hexdigest()
        if (fault['build'] != build or fault['reason'] != 'guest fault 6'
                or int(fault['regs'][-1],16) != 0x401081 or fault['seed'] != 1):
            raise ValueError('unexpected BF2 stop')
        return json.dumps(dict(records=[fault]))


def maple_stop(project):
    # Use the project adapter's private world, randomized loopback ports and
    # separate browser profile. The build must already contain the tail jump.
    sys.path.insert(0, str(project/'tools/s6'))
    import core_scene as scene
    from wasm_candidate import HOST, digest
    with redirect_stdout(sys.stderr), scene.world(HOST.parent,'startup') as (folder,_), scene.fixture.process(
            [sys.executable,'-B',folder/'play.py'], project, folder/'driver.log', True) as driver:
        log = folder/'play.log'
        for _ in range(1200):
            text = log.read_text(errors='replace') if log.exists() else ''
            start = text.rfind('S3_STOP ')
            if start >= 0 and 'S3_COUNTER ' in text[start:]:
                break
            if driver.poll() is not None:
                raise RuntimeError('Maple stopped without a complete diagnostic')
            time.sleep(.2)
        else:
            raise TimeoutError('no Maple diagnostic')
        stop = ''.join(line+'\n' for line in text[start:].splitlines() if line.startswith('S3_'))
        if not stop.startswith('S3_STOP untranslated_pc 009f19f7 ') or 'S3_BUILD '+digest(HOST) not in stop:
            raise ValueError('unexpected Maple stop')
        return stop


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', choices=['bf','maple'])
    parser.add_argument('project', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    probe = bf_stop if args.game == 'bf' else maple_stop
    result = probe(args.project.resolve(strict=True))
    with args.output.open('x') as stream:
        stream.write(result)
