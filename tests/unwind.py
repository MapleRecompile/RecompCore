"""Run the pinned guest unwinder with synthetic callbacks and x86 frame metadata."""
from pathlib import Path
import os
import sys
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from recompcore.dependencies import checked_kit
runtime=checked_kit()/'runtime'
source=(runtime/'msvc_eh.cpp').read_text()
parts=[('constexpr uint32_t END','[[noreturn]] void fail('),
       ('void memory(','void pass('),('void discard_frame(','// VC8 std::exception'),
       ('jmp_buf *recomp_msvc_frame_enter(','void recomp_msvc_callback_leave(')]
with tempfile.TemporaryDirectory(prefix='core-unwind-') as tmp:
    folder=Path(tmp)
    (folder/'unwind.inc').write_text('\n'.join(source[source.index(a):source.index(b,source.index(a))] for a,b in parts))
    def run(*cmd):
        subprocess.run(cmd,cwd=folder,env=dict(os.environ,BINARYEN_CORES='1'),timeout=90,check=True)
    args=['-std=c++20','-UNDEBUG','-I',runtime,'-I',folder,root/'tests/unwind.cpp']
    run('c++',*args,'-o','native')
    run('./native')
    run('em++',*args,'-fwasm-exceptions','-sSUPPORT_LONGJMP=wasm','-sENVIRONMENT=node','-o','unwind.js')
    run('node','unwind.js')
