"""Serial S11.3 functional gate. Uses the pinned local consumers and no shared build writes."""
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


def verify(bf,maple):
    base=ROOT/'docs/baselines'
    expected=json.loads((base/'bf-import-parity.json').read_text())
    maple_contracts=json.loads((base/'maple-contracts.json').read_text())
    check_kernel(bf)
    for project,suites in [(ROOT,('win32','tls_steps','wait')),
                           (bf,('threads','allocation_sizes','guest_heap','exit_tables'))]:
        for suite in suites:
            subprocess.run(['node',f'tests/{suite}.mjs'],cwd=project,check=True)
    vectors=subprocess.check_output(['node',ROOT/'tests/vm_parity.mjs'])
    for key,args,payload in [('vm',['tests/vm_dispatch.mjs'],vectors),
                             ('kernel',['tests/kernel_dispatch.mjs','--mapping-cases'],
                              (ROOT/'tests/mapping_cases.json').read_bytes())]:
        result=json.loads(subprocess.check_output(['node',*args],input=payload,cwd=bf))
        if result!=expected[key] or result['wasm']!=expected['wasm']:
            raise ValueError('changed linked BF2 kernel evidence '+key)
    for suite in ('wait','heap','vm','tls'):
        if run(maple,suite)!=maple_contracts[suite]:
            raise ValueError('changed Maple kernel evidence '+suite)
    if maple_contracts['vm']['vectors']!=expected['vm']['vectors']:
        raise ValueError('different VM inputs')
    print('Kernel state, thread isolation, handle lifetime, waits, heap and page checks passed')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bf',type=Path)
    parser.add_argument('maple',type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='core-kernel-') as temp:
        os.environ.update(TMPDIR=temp,EMCC_CORES='1',BINARYEN_CORES='1',PYTHONDONTWRITEBYTECODE='1')
        verify(args.bf.resolve(),args.maple.resolve())
