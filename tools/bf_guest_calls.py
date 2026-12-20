"""Replay linked PE exports independently of game startup and gameplay counts."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

BASELINE=Path(__file__).resolve().parents[1]/'docs/baselines/bf-guest-calls.json'
SUITES={'d3dx':('d3dx9_25.dll',25,55),'msvcp':('msvcp71.dll',157,333),
        'memory':('memory.dll',4,18)}
# VC7 virtual base constructors take a trailing most-derived flag absent from the name.
STREAM='??0?$basic_{}stringstream@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@QAE@'
INITIAL='ABV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@1@H@Z'
HIDDEN={STREAM.format(k)+'H@Z':1 for k in ('o','')}
HIDDEN.update({STREAM.format(k)+INITIAL:2 for k in ('i','')})


def collect(project):
    files=['tests/guest_exports.mjs','tests/guest_dispatch.mjs','web/strings.mjs']
    reports={}
    for suite in SUITES:
        script=f'tests/{suite}_exports.mjs'
        files.append(script)
        small,large=[json.loads(subprocess.check_output(['node',script,str(step)],cwd=project))
                     for step in (1,4096)]
        if small!=large:
            raise ValueError('divergent guest calls '+suite)
        reports[suite]=small
    reports['sources']={f:hashlib.sha256((project/f).read_bytes()).hexdigest() for f in files}
    return reports


def scope(api,suite):
    if suite=='memory':
        if 'max_alloc_size' in api:
            return 'Read back changed and default allocation limits.', 'none'
        return 'Allocate distinct blocks, check sizes and contents, release in reverse order.', 'allocation failure untested'
    if suite=='d3dx':
        if api=='D3DXGetImageInfoFromFileInMemory':
            return 'Uncompressed RGB BMP and ARGB DDS metadata only.', 'HRESULT'
        if api.startswith('D3DXCreate'):
            return 'COM object creation and vtable calls without a device.', 'HRESULT'
        if api=='D3DXGetShaderConstantTable':
            return 'Synthetic shader tokens with and without CTAB.', 'HRESULT'
        if api=='D3DXGetShaderVersion':
            return 'Synthetic shader version tokens.', 'invalid input untested'
        if api=='D3DXMatrixInverse':
            return 'Invertible and singular matrices.', 'NULL for singular matrix'
        if api.startswith('D3DXCompute'):
            return 'Three vertices with 16-byte stride.', 'HRESULT'
        return 'Fixed numeric fixtures in guest memory, no rendering.', 'invalid input untested'
    if '_Lockit' in api:
        return 'Uncontended constructor and destructor only.', 'contention untested'
    if 'complex' in api:
        return 'Fixed complex operands.', 'exception path untested'
    if 'basic_string@' in api and 'stream' not in api:
        return 'In-memory VC7 strings, valid storage only.', 'exception path untested'
    return 'Isolated VC7 calls with no external file IO.', 'exception path untested'


def attach(rows,report,tables,fixture):
    index={(r['dll'],r['api']):r for r in rows if r['project']=='ReBF2'}
    for suite,(dll,count,total) in SUITES.items():
        result=report[suite]
        entries=result['entries']
        if (result['dll']!=dll or result['wasm']!=fixture['wasm'] or len(entries)!=count
                or not re.fullmatch('[a-f0-9]{64}',result['trace']) or result['calls']!=total
                or sum(e['calls'] for e in entries.values())>total):
            raise ValueError('invalid guest report '+suite)
        kinds=fixture['import_kinds'][dll]
        for api,e in entries.items():
            row=index.get((dll,api))
            if (not row or row.get('guest_export')!='guest export '+dll+'!'+api
                    or row.get('status') in ('stub','conflict') or row.get('calls')
                    or row.get('candidate') or row.get('isolated') or row.get('abi_only')
                    or api in kinds['data'] or api in kinds['forwarded']
                    or tables[dll].get(api)!=e['rva'] or not e['owners']
                    or sorted(row['owners'])!=e['owners'] or row['convention']!=e['cc']
                    or type(e['calls']) is not int or e['calls']<=0 or type(e['words']) is not int):
                raise ValueError('invalid guest export '+api)
            if suite=='msvcp' and api in HIDDEN:
                n=HIDDEN[api]
                if (row['convention']!='thiscall' or row['returns']!='this' or row['words']!=n
                        or row['argument_bits']!=[32]*n or e['words']!=n+1):
                    raise ValueError('unexpected stream constructor '+api)
                row.update(words=n+1,argument_bits=[32]*(n+1),
                           declaration=f'llvm-undname i686 thiscall/{n} + observed virtual base flag ({n+1} slots)')
            if row['words']!=e['words']:
                raise ValueError('invalid guest stack '+api)
            detail,error=scope(api,suite)
            row.update(isolated=f"{suite}_exports.mjs ({e['calls']})",scope=detail,
                       thread='guest',browser='none',blocking=api.startswith('??0_Lockit'),error=error)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    result=collect(args.project)
    if args.write:
        BASELINE.write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
    elif result!=json.loads(BASELINE.read_text()):
        raise SystemExit('changed guest exports')
