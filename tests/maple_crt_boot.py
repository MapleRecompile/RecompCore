"""One serial offline launch with current CRT, startup and runtime overlays."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

from maple_browser import launch,digest
from maple_config import configure


def check(project):
    root=Path(__file__).resolve().parents[1]
    base=project/'build/wasm'
    with TemporaryDirectory(prefix='core-crt-boot-') as tmp:
        build=Path(tmp).resolve()
        env=dict(os.environ,TMPDIR=tmp,EMCC_CORES='1',BINARYEN_CORES='1',
                 RECOMP_CORE_ROOT=str(root),RECOMP_KIT_ROOT=str(project/'tools/vendor/recomp-kit'))
        configure(project,build,env,[])
        commands=json.loads((build/'compile_commands.json').read_text())
        plan=subprocess.check_output(['ninja','-t','commands','v083-startup'],cwd=base,text=True)
        line,=[x for x in plan.splitlines() if ' -o bin/v083-startup.js ' in x]
        args=shlex.split(line.split(' && ')[1])
        if Path(args[0]).name!='em++':raise ValueError('unexpected linker')
        args[args.index('-o')+1]=str(build/'v083-startup.js')
        for suffix in ('recomp_runtime.dir/__/generated/s4_kernel32.cpp.o','v083-startup.dir/startup.cpp.o',
                       'v083-startup.dir/clipboard.cpp.o','/generated/s4_waveout.cpp.o',
                       'v083-startup.dir/nls.cpp.o','backends/audio/miles.cpp.o','import-policy.cpp.o',
                       'recomp_runtime.dir/__/generated/memory.cpp.o','recomp_runtime.dir/__/generated/oleaut32.cpp.o',
                       'recomp_runtime.dir/__/generated/msvc_eh.cpp.o','recomp_runtime.dir/__/generated/crt_cpp.cpp.o',
                       'recomp_runtime.dir/__/generated/crt_stdio.cpp.o'):
            entry,=[x for x in commands if x['output'].endswith(suffix)]
            obj=entry['output']
            previous=obj
            if previous not in args and suffix.endswith(('/crt_stdio.cpp.o','/crt_cpp.cpp.o')):
                previous=obj.replace('/__/generated/','/')
            if previous not in args and suffix.endswith('/s4_waveout.cpp.o'):
                previous='kit-dx/CMakeFiles/recomp_dx.dir/waveout.cpp.o'
            if args.count(previous)!=1:raise ValueError('unexpected base object '+previous)
            subprocess.run(shlex.split(entry['command']),cwd=entry['directory'],env=env,check=True)
            args[args.index(previous)]=str(build/obj)
        def inputs():
            return [digest(base/item) for item in args if item.endswith(('.o','.a'))]
        before=inputs()
        if subprocess.run(args,cwd=base,env=env).returncode:raise RuntimeError('offline link failed')
        if inputs()!=before:raise ValueError('objects changed during link')
        guest=launch(project,build/'offline',build)
        steps,=[s for s in guest['milestones'] if s.startswith('S3_COUNTER ')]
        if not steps.endswith(' fallback=0'):raise ValueError(steps)


if __name__=='__main__':
    check(Path(sys.argv[1]).resolve())
