"""Check or refresh the paired ReBF2 startup and per-call evidence files."""
import argparse
import json
from pathlib import Path
import subprocess
import re
import sys
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]
REFERENCE='62b7bb0b8a032576efa603e31b1e0e99e5e034a0'


def optional_exports(project,locks):
    if str(ROOT) not in sys.path:
        sys.path.insert(0,str(ROOT))
    from tools.api_matrix import bf_imports
    names=sorted({name for _,dll,name in bf_imports(project) if dll.lower()=='binkw32.dll'})
    bink=json.loads(subprocess.check_output([sys.executable,'-B','tests/bink_abi.py',*names],cwd=project))
    if bink['runtime']!=locks['binkw32.dll'] or set(names)!=bink['words'].keys():
        raise ValueError('wrong Bink export inventory')
    # Compile an explicit call so the compiler supplies the MSVC-decorated name.
    source='static_assert(sizeof(void*)==4,"x86"); void release(void *p){::operator delete(p);}'
    ir=subprocess.check_output(['clang++','-target','i686-pc-windows-msvc','-std=c++17','-x','c++',
                                '-','-S','-emit-llvm','-o','-'],input=source,text=True)
    symbols=re.findall(r'^declare (?:dso_local )?void @"([^"]+)"\(ptr[^,)]*\)',ir,re.M)
    if symbols!=['??3@YAXPAX@Z']:
        raise ValueError('unexpected MSVC operator delete ABI')
    return dict(bink=bink,delete=symbols[0])


def parity(project):
    result=json.loads(subprocess.check_output(['node','tests/import_parity.mjs'],cwd=project))
    locale=json.loads(subprocess.check_output([sys.executable,'-B','tests/locale_abi.py'],cwd=project))
    locks=json.loads((project/'profiles/bf2-150/inputs.lock.json').read_text())['files']
    result['optional_exports']=optional_exports(project,locks)
    from tools.haptic import evidence as haptic_evidence,object_evidence,device_evidence
    result['haptic_devices']=device_evidence(project,locks['NovintHFX.dll'])
    result['haptic_objects']=object_evidence(project,locks['NovintHFX.dll'])
    result['haptic']=haptic_evidence(project,locks['NovintHFX.dll'])
    from tools.guest_exports import import_kinds
    result['import_kinds']=import_kinds(project,locks)
    from tools.msvc_signatures import return_evidence
    result['cpp_returns']=return_evidence(project,locks)
    locked=locks['msvcr71.dll']
    if locale!={'runtime':locked,'stack_inputs':0}:
        raise ValueError('unexpected locale ABI')
    result['locale']=locale
    crt=json.loads(subprocess.check_output([sys.executable,'-B','tests/crt_abi.py'],cwd=project))
    if crt['runtime']!=locked or crt['caller']!=locks['msvcp71.dll']:
        raise ValueError('wrong CRT export fixture')
    result['crt_exports']=crt
    data=json.loads(subprocess.check_output(['node','tests/crt_data.mjs'],cwd=project))
    if data['wasm']!=result['wasm']:
        raise ValueError('wrong CRT data fixture')
    if data['errors']!=crt['errors']:
        raise ValueError('guest error table differs from VC71')
    result['crt_data']=data['sites']
    result['guest_debug']=json.loads(subprocess.check_output(['node','tests/debug_dispatch.mjs'],cwd=project))
    result['seh']=json.loads(subprocess.check_output(['node','tests/seh_dispatch.mjs'],cwd=project))
    result['crt_objects']=json.loads(subprocess.check_output(['node','tests/crt_objects.mjs'],cwd=project))
    vectors=subprocess.check_output(['node',ROOT/'tests/vm_parity.mjs'])
    vm=json.loads(subprocess.check_output(['node','tests/vm_dispatch.mjs'],input=vectors,cwd=project))
    if vm['wasm']!=result['wasm'] or (vm['allocs'],vm['frees'])!=(130,126):
        raise ValueError('invalid virtual memory trace')
    result['vm']=vm
    for suite in ('exit_tables','threads'):
        subprocess.run(['node',f'tests/{suite}.mjs'],cwd=project,check=True)
    print(len(result['counts']),'linked interfaces',sum(result['counts'].values()),'isolated comparisons')
    for suite in ('kernel','crt','audio','user','winsock','codec','system','optional','mixer'):
        command=['node',f'tests/{suite}_dispatch.mjs']
        vectors=None
        if suite=='kernel':
            command.append('--mapping-cases')
            vectors=(ROOT/'tests/mapping_cases.json').read_bytes()
        evidence=json.loads(subprocess.check_output(command,input=vectors,cwd=project))
        if evidence['wasm']!=result['wasm']:
            raise ValueError(suite+' fixture belongs to a different build')
        print(len(evidence['counts']),suite,'interfaces',sum(evidence['counts'].values()),'dispatcher calls')
        result[suite]=evidence
    return result


def collect(project):
    with TemporaryDirectory(prefix='core-probe-') as tmp:
        report=Path(tmp)/'probe.json'
        subprocess.run([sys.executable,'-B',ROOT/'tools/compare_boot.py',project,REFERENCE,report,'--audit'],
                       check=True,stdout=subprocess.DEVNULL)
        data=json.loads(report.read_text())
    print(len(data['audited']),'interfaces',sum(data['checked'].values()),'direct',
          sum(data['resumed'].values()),'resumed')
    fixture=parity(project)
    if fixture['wasm']!=data['wasm']:
        raise ValueError('parity fixture belongs to a different build')
    return {
        'bf-import-parity':fixture,
        'bf-startup-api':{k:data[k] for k in ('wasm','calls','resolutions','audited')},
        'bf-stack':{k:data[k] for k in ('wasm','checked','deferred','resumed','trace','reference')}
    }


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    for name,data in collect(args.project).items():
        path=ROOT/'docs/baselines'/(name+'.json')
        if args.write:
            path.write_text(json.dumps(data,sort_keys=True,indent=2)+'\n')
        elif json.loads(path.read_text())!=data:
            raise ValueError('startup evidence changed '+name)
