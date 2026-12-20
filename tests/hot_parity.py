"""Build the generated ReMaple hot handlers in a private native and Wasm fixture."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def capture(project,driver,script,cases):
    tools=project/'tools/s8'
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',EMCC_CORES='1',BINARYEN_CORES='1')
    with tempfile.TemporaryDirectory(prefix='rc-hot-') as tmp:
        work=Path(tmp)
        env['TMPDIR']=tmp
        bodies=subprocess.check_output([sys.executable,'-B',tools/'contract_sources.py','--hot'],cwd=project,env=env)
        (work/'hot-bodies.inc').write_bytes(bodies)
        prefix,mark,_=(tools/'hot.test.cpp').read_text().partition('int main(){')
        if not mark:
            raise ValueError('missing guest arena harness')
        (work/'driver.cpp').write_text(prefix+driver)
        opts=['-std=c++20','-UNDEBUG','-iquote',tools]
        for path in ('backends','tools/bin/s3/gen','tools/vendor/recomp-kit/runtime','tools/vendor/recomp-kit','runtime','platforms/wasm'):
            opts.extend(['-I',project/path])
        def run(*args,stdin=None):
            return subprocess.check_output(args,cwd=work,env=env,input=stdin,timeout=120)
        run('c++',*opts,'driver.cpp','-o','native')
        native=run('./native')
        run('em++',*opts,'driver.cpp','-fwasm-exceptions','-sENVIRONMENT=node','-o','guest.js')
        wasm=run('node','guest.js')
        js=run('node',script,stdin=json.dumps(cases).encode())
        return native,wasm,js
