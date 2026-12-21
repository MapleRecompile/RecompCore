"""Compare the generated VM option with the default during offline startup."""
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
from unittest.mock import patch

import maple_browser
from maple_config import configure


def instrument(source):
    for api,n in [('VirtualAlloc',4),('VirtualFree',3)]:
        signature=f'void k_{api}(X86 *c)'
        body,=re.findall('^'+re.escape(signature)+r' \{.*?^\}',source,re.M|re.S)
        fields=['tid','sp','prior','get_last_error()','result']+[f'arg(c,{i})' for i in range(n)]
        wrapper=f'''{signature} {{
    const auto sp=c->r[R_ESP], tid=cur_thread_id(), prior=get_last_error();
    uint32_t regs[7], frame[{n+1}];
    memcpy(regs,c->r+1,sizeof regs);
    memcpy(frame,g_mem+sp,sizeof frame);
    observed_{api}(c);
    const auto result=c->r[R_EAX];
    if (tid!=cur_thread_id() || memcmp(regs,c->r+1,sizeof regs) ||
        memcmp(frame,g_mem+sp,sizeof frame)) std::abort();
    std::fprintf(stderr,"S11_STACK VM {api} {' '.join(['%08x']*len(fields))}\\n",{','.join(fields)});
}}'''
        source=source.replace(body,body.replace('k_'+api+'(','observed_'+api+'(',1)+'\n'+wrapper)
    return source


def run(project,build):
    root=Path(__file__).resolve().parents[1]
    env=dict(os.environ,TMPDIR=str(build),EMCC_CORES='1',BINARYEN_CORES='1',RECOMP_CORE_ROOT=str(root),
             RECOMP_KIT_ROOT=str(project/'tools/vendor/recomp-kit'),PYTHONDONTWRITEBYTECODE='1')
    objects=[]
    for candidate,folder in [(True,build),(False,build/'control')]:
        configure(project,folder,env,[] if candidate else ['-DV083_CORE_VM=OFF'])
        kernel=folder/'generated/s4_kernel32.cpp'
        source=kernel.read_text()
        if ('core_vm_change(' in source)!=candidate:
            raise ValueError('unexpected virtual memory configuration')
        kernel.write_text(instrument(source))
        commands=json.loads((folder/'compile_commands.json').read_text())
        wide='recomp_runtime.dir/'+('__/generated/' if candidate else '')+'kernel32_wide.cpp.o'
        for suffix in (wide,'recomp_runtime.dir/__/generated/s4_kernel32.cpp.o','v083-startup.dir/startup.cpp.o',
                       'recomp_runtime.dir/__/generated/s6_user32_vcl.cpp.o',
                       'v083-startup.dir/clipboard.cpp.o','/generated/s4_waveout.cpp.o',
                       'recomp_runtime.dir/__/generated/crt_cpp.cpp.o',
                       'recomp_runtime.dir/__/generated/crt_stdio.cpp.o',
                       'recomp_runtime.dir/__/generated/msvc_eh.cpp.o',
                       'v083-startup.dir/nls.cpp.o','backends/audio/miles.cpp.o',
                       'recomp_runtime.dir/__/generated/memory.cpp.o',
                       'recomp_runtime.dir/__/generated/oleaut32.cpp.o','import-policy.cpp.o'):
            entry,=[x for x in commands if x['output'].endswith(suffix)]
            obj=entry['output']
            command=shlex.split(entry['command'])
            if suffix==wide:
                if (Path(entry['file']).parent==folder/'generated')!=candidate:
                    raise ValueError('wrong wide kernel source')
                # The existing link line uses the original kit object name.
                obj=obj.replace('recomp_runtime.dir/__/generated/','recomp_runtime.dir/')
                command[command.index('-o')+1]=obj
            if candidate:
                objects.append(obj)
            elif suffix!=wide and not suffix.endswith('/s4_kernel32.cpp.o'):
                (folder/obj).parent.mkdir(parents=True,exist_ok=True)
                (folder/obj).hardlink_to(build/obj)
                continue
            subprocess.run(command,cwd=entry['directory'],check=True,env=env)
    # Collect the full records from the existing worker diagnostics on all three launches.
    launch=maple_browser.launch
    traces=[]
    def capture(*args,**kwargs):
        report=launch(*args,**kwargs)
        steps=[s for s in report['stacks'] if s.startswith('S11_STACK VM ')]
        if not steps or not any(' VirtualAlloc ' in s for s in steps):
            raise ValueError('missing allocation trace')
        traces.append(steps)
        return report
    with patch.object(maple_browser,'launch',capture):
        maple_browser.compare(project,build,objects,reference_dir=build/'control',replay_clock=True,stack=True)
    if len(traces)!=3 or not traces[0]==traces[1]==traces[2]:
        raise ValueError(('VM traces differ',traces))
    print(*traces[0],sep='\n')


    if len(sys.argv)>2:
        replay(project,build,Path(sys.argv[2]),traces[0])


def replay(project,build,output,offline):
    sys.path[:0]=[str(project/'tools/s6'),str(Path(__file__).resolve().parents[1])]
    from core_scene import run as play
    from tools.maple_calls import ROUTES,digest,events,summarize
    from recompcore.candidate import replay_frames
    data={'offline':offline}
    for scene,states in ROUTES.items():
        samples={}
        for name,folder in [('reference',build/'reference'),('candidate',build)]:
            wasm=folder/'v083-startup.wasm'
            sha=digest(wasm)
            reports={}
            def capture(mode,lines):
                if mode in reports:
                    raise ValueError('duplicate VM replay')
                vm=[s for s in lines if s.startswith('S11_STACK VM ')]
                report=summarize([s for s in lines if not s.startswith('S11_STACK VM ')])
                count=sum(v for k,v in report['calls'].items() if k.lower() in
                          ('kernel32.dll!virtualalloc','kernel32.dll!virtualfree'))
                if len(vm)!=count or not count:
                    raise ValueError('incomplete VM replay')
                reports[mode]=dict(report,vm=vm)
                print(scene,name,mode,len(vm),'VM calls',flush=True)
            rows=play(folder,scene,0,sha,observe_calls=capture)
            replay_frames(rows,scene,0,sha,'v083-startup.wasm',states.split())
            if digest(wasm)!=sha:
                raise ValueError('changed VM build')
            for mode,report in reports.items():
                report['frames']={r['state']:r['hash'] for r in rows if r['mode']==mode}
            samples[name]=dict(scene=scene,wasm=sha,reports=reports)
            list(events(samples[name]))
        data[scene]={'builds':{k:v['wasm'] for k,v in samples.items()}}
        for mode in ('cold','warm'):
            a,b=[samples[k]['reports'][mode] for k in ('reference','candidate')]
            delta={key:sorted(a[key].keys()^b[key].keys()) for key in ('calls','resolved','absent')}
            changed=sum(a['calls'][k]!=b['calls'][k] for k in a['calls'].keys()&b['calls'].keys())
            data[scene][mode]=dict(delta=delta,frequency_changes=changed,
                **{k:{field:v['reports'][mode][field] for field in ('vm','frames','total')} for k,v in samples.items()})
            print(scene,mode,'same VM',a['vm']==b['vm'],'API differences',delta,flush=True)
    with output.open('x') as out:
        json.dump(data,out,sort_keys=True,indent=2)
        out.write('\n')


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='core-maple-vm-') as folder:
        run(Path(sys.argv[1]).resolve(),Path(folder).resolve())
