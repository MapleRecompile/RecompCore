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
parts=[('constexpr uint32_t END','[[noreturn]] void fail('),
       ('void memory(','void zero('),('void discard_frame(','// VC8 std::exception'),
       ('jmp_buf *recomp_msvc_frame_enter(','void recomp_msvc_callback_leave(')]
def bodies(kit,source=None):
    if source is None:
        source=(kit/'msvc_eh.cpp').read_text()
    seh=(kit/'seh.cpp').read_text()
    result=[source[source.index(a):source.index(b,source.index(a))] for a,b in parts]
    for sig in ('void fill_context(', 'void recomp_seh_capture_context('):
        i=seh.index(sig)
        result.append(seh[i:seh.index('\n}',i)+2])
    constant='constexpr uint32_t CONTEXT_BYTES = 0x2cc;'
    if constant not in seh:
        raise ValueError('unexpected guest context layout')
    return '\n'.join([constant,*result[-2:],*result[:-2]])


def main():
    with tempfile.TemporaryDirectory(prefix='core-unwind-') as tmp:
        folder=Path(tmp)
        (folder/'unwind.inc').write_text(bodies(runtime))
        def run(*cmd):
            subprocess.run(cmd,cwd=folder,env=dict(os.environ,TMPDIR=tmp,EMCC_CORES='1',BINARYEN_CORES='1'),timeout=90,check=True)
        args=['-std=c++20','-UNDEBUG','-I',runtime,'-I',folder,root/'tests/unwind.cpp']
        run('c++',*args,'-o','native')
        run('./native')
        run('em++',*args,'-fwasm-exceptions','-sSUPPORT_LONGJMP=wasm','-sENVIRONMENT=node','-o','unwind.js')
        run('node','unwind.js')


if __name__=='__main__':
    main()
