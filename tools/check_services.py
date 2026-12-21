"""Run S11.4 and S11.5 isolated consumer checks serially, with no browser or benchmarks."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tools.api_ledger import check_kernel
from tools.maple_contracts import run

GROUPS={
    'services':('win32 time crt','text_parity crt_integer','io compat nls system input hot legacy registration'),
    'interop':('avi com seh variants winsock system_parameters','variant_parity gdi_parity','ole throw unwind seh ui gdi network waveout sound input hot contracts compat io beep registration')
}


def verify(bf,maple,groups):
    base=ROOT/'docs/baselines'
    expected=json.loads((base/'maple-contracts.json').read_text())
    fixture=json.loads((base/'bf-import-parity.json').read_text())
    check_kernel(bf)
    verified=set()
    for group in groups:
        js,pairs,suites=GROUPS[group]
        for name in js.split():
            subprocess.run(['node',ROOT/'tests'/(name+'.mjs')],cwd=ROOT,check=True)
        if group=='services':
            subprocess.run(['node','tests/strings.mjs'],cwd=bf,check=True)
            subprocess.run(['node',ROOT/'tests/registry_dispatch.mjs',bf,fixture['wasm']],check=True)
        if group=='interop':
            subprocess.run(['node',ROOT/'tests/com_queue.mjs',bf],check=True)
            subprocess.run([sys.executable,'-B',ROOT/'tools/compare_com.py',bf],check=True)
            subprocess.run(['node',ROOT/'tests/worker_boundary.mjs',bf,maple],check=True)
            subprocess.run(['node','--test','tools/s7/network.test.mjs','tools/s8/network.test.mjs'],cwd=maple,check=True)
            subprocess.run(['node','tests/threads.mjs'],cwd=bf,check=True)
            subprocess.run(['node','tests/archive_prefetch.mjs'],cwd=bf,check=True)
        for pair in pairs.split():
            subprocess.run([sys.executable,'-B',ROOT/'tests'/(pair+'.py'),maple],cwd=ROOT,check=True)
        for suite in suites.split():
            if suite in verified:continue
            if run(maple,suite)!=expected[suite]:
                raise ValueError('changed Maple contract '+suite)
            verified.add(suite)
        print(group,'passed',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bf',type=Path)
    parser.add_argument('maple',type=Path)
    parser.add_argument('--group',choices=GROUPS,action='append')
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='core-services-') as temp:
        os.environ.update(TMPDIR=temp,EMCC_CORES='1',BINARYEN_CORES='1',PYTHONDONTWRITEBYTECODE='1')
        verify(args.bf.resolve(),args.maple.resolve(),args.group or GROUPS)
