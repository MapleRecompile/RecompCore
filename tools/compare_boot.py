"""Compare ReBF2 startup against a local Git revision with one linked Wasm and fixed clocks."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('bf',type=Path)
parser.add_argument('revision')
parser.add_argument('output',type=Path)
args = parser.parse_args()
bf = args.bf.resolve()
revision = subprocess.check_output(['git','rev-parse','--verify','--end-of-options',
                                    args.revision+'^{commit}'],cwd=bf,text=True).strip()


def probe(tree):
    import os
    raw = subprocess.check_output(['node','--import',root/'tests/fixed_clock.mjs','tools/probe.mjs',
                                   'msvcp71.dll','Memory.dll','dice_py.dll','BF2.exe'],
                                  env=dict(os.environ,BF2_D3DX='1',BF2_TRACE='',BF2_CHECKPOINT=''),
                                  cwd=tree,timeout=180)
    data = json.loads(raw)
    if [r['reason'] for r in data['records']] != ['returned']*3+['CreateDevice requires WebGPU']:
        raise ValueError('unexpected stop')
    return data


with tempfile.TemporaryDirectory() as tmp:
    old = Path(tmp)
    archive = subprocess.check_output(['git','archive',revision,'web','tools/assets.mjs','tools/probe.mjs'],cwd=bf)
    subprocess.run(['tar','-xf','-'],input=archive,cwd=old,check=True)
    (old/'build').mkdir()
    (old/'build/web').symlink_to(bf/'build/web')
    before,after = probe(old),probe(bf)
    if before!=after:
        raise ValueError('probe reports differ')
    args.output.write_text(json.dumps(after))
    with (bf/'build/web/bf2fx.wasm').open('rb') as f:
        print(hashlib.file_digest(f,'sha256').hexdigest(),len(after['calls']),sum(after['calls'].values()))
