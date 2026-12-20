"""Exercise both pinned checkouts without a server, live accounts or network."""
from pathlib import Path
import argparse
import os
import subprocess
import sys

root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('bf',type=Path)
parser.add_argument('maple',type=Path)
parser.add_argument('--staged',action='store_true',help='include local entry audit fixtures')
args=parser.parse_args()
bf,maple=args.bf.resolve(),args.maple.resolve()
py=sys.executable
env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1')
env.pop('RECOMP_CORE_ROOT',None)
env.pop('PYTHONPATH',None)


def run(project,*command):
    subprocess.run(command,cwd=project,env=env,check=True)


for project,files in [(bf,['boot.mjs','d3d9.mjs','gpu.mjs','threads.mjs','gpu/d9wg_uploads.js','gpu/webgpu_host.js','gpu/d3d9_executor.js','audio.mjs','input.mjs','offline.mjs']),
                      (maple,['gpu.mjs','resources.mjs','network.mjs','input.mjs'])]:
    run(project,py,'-c',"import sys;sys.path.insert(0,'tools');from core_loader import activate;assert activate()")
    run(project,py,root/'tools/sync_web.py',*[project/'web'/name for name in files])
    for name in files:
        run(project,'node','--check','web/'+name)
for test in 'gpu_request pipelines variants warmup'.split():
    run(root,'node','tests/'+test+'.mjs')
for test in 'device_lifecycle device_reset retired_readbacks shader_retirement files installation replay_readbacks guest_heap import_trace effect_cache d3d9 timing threads offline lan strings audio input gpu_draw_state pipeline_cache present_queue'.split():
    run(bf,'node','tests/'+test+'.mjs')
for test in 'direct_calls chain layout entry_hints extra_chain'.split():
    run(bf,py,'tests/'+test+'.py')
run(maple,py,'tools/s9/bootstrap.py','wasm','--check')
run(maple,py,'tools/s9/test_source.py')
run(maple,py,'-m','unittest','discover','-s','tools/s8','-p','test_dispatch_versions.py')
run(maple,'node','--test','tools/s7/gpu.test.mjs','tools/s7/network.test.mjs',
    'tools/s7/resources.test.mjs','tools/s85/keyboard.test.mjs')
if args.staged:
    run(maple,py,'tools/s6/test_entry_repair.py')
    run(maple,py,'tools/s6/check_core_recovery.py')
run(root,'node',root/'tools/gpu_consumers.mjs',bf,maple)
