"""Configure an isolated source build and compile only the changed Wasm units."""
from pathlib import Path
import os
import json
import shlex
import re
import subprocess
import sys
import tempfile

root=Path(__file__).resolve().parents[1]
project=Path(sys.argv[1]).resolve()
src=project/'generated/v083'
env=dict(os.environ,RECOMP_CORE_ROOT=str(root),PYTHONDONTWRITEBYTECODE='1')
with tempfile.TemporaryDirectory() as folder:
    build=Path(folder)
    subprocess.run(['emcmake','cmake','-S',project/'runtime','-B',build,'-G','Ninja',
                    '-DCMAKE_EXPORT_COMPILE_COMMANDS=ON','-DREMAPLE_SOURCE_BUILD=ON',f'-DS3_GAME_DIR={src}/wasm',f'-DSEED_DIR={src}/src',
                    '-DV083_STRICT_AOT=OFF','-DV083_SIZE_TRIAL=OFF','-DV083_WRITE_GUARD=OFF',
                    '-DS4_NATIVE_MEDIA=OFF','-DV083_CORE_TLS=ON','-DV083_CORE_WAIT=ON' if '--wait' in sys.argv else '-DV083_CORE_WAIT=OFF','-DCMAKE_C_FLAGS=-pthread',
                    '-DCMAKE_CXX_FLAGS=-pthread -fwasm-exceptions -Wno-error'],env=env,check=True)
    commands=json.loads((build/'compile_commands.json').read_text())
    objects=[]
    for suffix in ('recomp_runtime.dir/__/generated/s4_kernel32.cpp.o','v083-startup.dir/startup.cpp.o'):
        entry, = [x for x in commands if x['output'].endswith(suffix)]
        objects.append(entry['output'])
        subprocess.run(shlex.split(entry['command']),cwd=entry['directory'],env=env,check=True)
    code=(build/'generated/s4_kernel32.cpp').read_text()
    if '--wait' in sys.argv and ('if (!core_valid_wait_handles(handles_, count)) {' not in code
            or code.count('core_try_wait(')!=2):
        raise ValueError('missing preflight, initial wait or deferred wait')
    functions=re.findall(r'^(?:void k_|bool kf_)Tls(?:Get|Set)Value\(X86 \*c\) \{.*?^\}',code,re.M|re.S)
    if len(functions)!=4 or 'std::atomic<bool> g_tls_used[TLS_SLOTS]{};' not in code:
        raise ValueError('unexpected TLS implementation')
    (build/'tls.inc').write_text('std::atomic<bool> g_tls_used[TLS_SLOTS]{};\n'+'\n'.join(functions))
    subprocess.run(['em++','-std=c++20','-UNDEBUG','-I',build,root/'tests/tls_driver.cpp',
                    '-sENVIRONMENT=node','-o',build/'test.js'],check=True)
    subprocess.run(['node',build/'test.js'],check=True)

    if '--browser' in sys.argv:
        from maple_browser import compare
        compare(project,build,objects,os.environ.get('MAPLE_EVENTS'))
