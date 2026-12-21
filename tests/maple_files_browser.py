"""Replay the previous and checked file/registry implementations under one clock."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
from unittest.mock import patch

import maple_browser
from maple_config import configure
from maple_stack import instrument,once,root

KERNEL='recomp_runtime.dir/__/generated/s4_kernel32.cpp.o'
REGISTRY='recomp_runtime.dir/__/generated/registry.cpp.o'
COMMON=('recomp_runtime.dir/__/generated/kernel32_wide.cpp.o','v083-startup.dir/startup.cpp.o',
        'recomp_runtime.dir/__/generated/s6_user32_vcl.cpp.o','v083-startup.dir/clipboard.cpp.o',
        '/generated/s4_waveout.cpp.o','recomp_runtime.dir/__/generated/crt_cpp.cpp.o',
        'recomp_runtime.dir/__/generated/crt_stdio.cpp.o','v083-startup.dir/nls.cpp.o',
        'backends/audio/miles.cpp.o','recomp_runtime.dir/__/generated/memory.cpp.o',
        'recomp_runtime.dir/__/generated/oleaut32.cpp.o','recomp_runtime.dir/__/generated/msvc_eh.cpp.o',
        'import-policy.cpp.o')


def verify(guest):
    records=[]
    counts=Counter()
    for line in guest['stacks']:
        if not line.startswith('S11_STACK IO '):
            continue
        _,_,api,thread,pop,result,error,regs,abi,size,digest=line.split()
        if int(regs) or int(abi):
            raise ValueError('bad ABI '+api)
        records.append((api,thread,pop,result,error,size,digest))
        counts[api]+=1
    expected={name:int(n) for line in guest['counts'] if line.startswith('S8_API ')
              for _,name,n in [line.split()] if name in counts or
              name.partition('!')[0].lower() in ('user32.dll','ws2_32.dll')}
    required={'DialogBoxParamA','WSAStartup','socket','PeekMessageA','RegCreateKeyExA','RegCloseKey','RegSetValueExA','RegQueryValueExA','GetLocalTime',
              'WideCharToMultiByte','MultiByteToWideChar','GetModuleFileNameA','GetModuleFileNameW',
              'SystemTimeToFileTime','GetSystemTimeAsFileTime','timeGetTime','QueryPerformanceCounter',
              'QueryPerformanceFrequency','memcpy','memset','FindFirstFileA','FindNextFileA'}
    if counts!=expected or not required<={name.split('!')[1] for name in counts}:
        raise ValueError('missing file or registry trace')
    return records


def filesystem_clock(glue,script,trace):
    # Mounts can supply metadata independently of MEMFS. Record the actual
    # stat inputs from the control and replay in order, like guest clocks.
    for name in ('atime','mtime','ctime'):
        expr=f'stat.{name}.getTime()'
        glue=once(glue,expr,f'(globalThis.s11Clock ? globalThis.s11Clock("stat_{name}",()=>{expr}) : {expr})')
    return original_clock(glue,script,trace)


original_clock=maple_browser.clock_probe


def compile_pair(project,build,probe):
    runtime=project/'tools/vendor/recomp-kit/runtime'
    env=dict(os.environ,TMPDIR=str(build),EMCC_CORES='1',BINARYEN_CORES='1',RECOMP_CORE_ROOT=str(root),
             RECOMP_KIT_ROOT=str(runtime.parent),PYTHONDONTWRITEBYTECODE='1')
    objects=[]
    for folder,legacy in [(build,False),(build/'control',True)]:
        configure(project,folder,env,['-DV083_CORE_FILES=OFF','-DV083_CORE_REGISTRY=OFF'] if legacy else [])
        source=(folder/'generated/s4_kernel32.cpp').read_text()
        if ((root/'runtime/file-kernel.inc').read_text() in source)==legacy:
            raise ValueError('incorrect file option')
        commands=json.loads((folder/'compile_commands.json').read_text())
        for suffix in (KERNEL,REGISTRY,*COMMON):
            entry,=[x for x in commands if x['output'].endswith(suffix)]
            obj=entry['output']
            args=shlex.split(entry['command'])
            if suffix==REGISTRY and any('V083_LEGACY_REGISTRY' in a for a in args)!=legacy:
                raise ValueError('incorrect registry option')
            if not legacy:
                objects.append(obj)
            elif suffix in COMMON:
                (folder/obj).parent.mkdir(parents=True,exist_ok=True)
                (folder/obj).hardlink_to(build/obj)
                continue
            if suffix=='import-policy.cpp.o':
                original=Path(entry['file'])
                code=instrument((runtime/'imports.cpp').read_text(),original.read_text())
                private=folder/original.name
                private.write_text(probe(code))
                args[args.index(str(original))]=str(private)
                args[1:1]=['-iquote',str(runtime),'-iquote',str(original.parent)]
            subprocess.run(args,cwd=entry['directory'],check=True,env=env)
    return objects


def run(project,build):
    point='        ++slot.returned;'
    objects=compile_pair(project,build,lambda code:once(code,point,point+'\n'+Path(__file__).with_suffix('.inc').read_text()))
    launch=maple_browser.launch
    traces=[]
    parts=[]
    def capture(*args,**kwargs):
        guest=launch(*args,**kwargs)
        parts.append([line.split()[2:] for line in guest['stacks'] if line.startswith('S11_STACK PART ')])
        traces.append(verify(guest))
        return guest
    with patch.object(maple_browser,'launch',capture), patch.object(maple_browser,'clock_probe',filesystem_clock):
        pair=maple_browser.compare(project,build,objects,reference_dir=build/'control',replay_clock=True,stack=True)
    if len(traces)!=3 or pair['reference']==pair['wasm']:
        raise ValueError('incomplete file comparison')
    for other in parts[1:]:
        print('directory field differences (metadata, times, names)',Counter(a[0] for a,b in zip(parts[0],other,strict=True) if a!=b))
    for label,observed in zip(('candidate','repeat'),traces[1:]):
        if observed!=traces[0]:
            fields=Counter((a[0],i) for a,b in zip(traces[0],observed) for i in range(len(a)) if a[i]!=b[i])
            repeated=Counter(a[0] for a,b in zip(traces[0],traces[2]) if a!=b)
            raise ValueError((label,len(observed),len(traces[0]),fields.most_common(8),repeated.most_common(8)))
    stats=Counter(k for k,_ in pair['clock'] if k.startswith('stat_'))
    return dict(stat_inputs=stats,reference=pair['reference'],wasm=pair['wasm'],calls=Counter(r[0] for r in traces[0]),
                bytes=sum(int(r[-2]) for r in traces[0]),trace=hashlib.sha256(json.dumps(traces[0]).encode()).hexdigest())


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='core-file-pair-') as tmp:
        evidence=run(Path(sys.argv[1]).resolve(),Path(tmp).resolve())
    print(json.dumps(evidence,sort_keys=True))
    if len(sys.argv)>2:
        Path(sys.argv[2]).write_text(json.dumps(evidence,sort_keys=True,indent=2)+'\n')
