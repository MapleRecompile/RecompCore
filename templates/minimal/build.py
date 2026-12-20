"""Self-contained synthetic PE32 fixture -> C++ -> browser Wasm."""
from pathlib import Path
from types import SimpleNamespace
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from recompcore.dependencies import checked_kit
from recompcore.pe import load_image
from recompcore.translate import translate_block


def fixture():
    data=bytearray(1024)
    data[:2]=b'MZ'
    struct.pack_into('<I',data,60,128)
    struct.pack_into('<4sHHIIIHH',data,128,b'PE\0\0',0x14c,1,0,0,0,224,0x102)
    opt=152
    for offset,value in [(0,0x10b),(4,512),(16,4096),(20,4096),(28,0x400000),
                         (32,4096),(36,512),(56,8192),(60,512),(68,3),(92,16)]:
        struct.pack_into('<I',data,opt+offset,value)
    struct.pack_into('<8sIIIIIIHHI',data,opt+224,b'.text',4,4096,512,512,0,0,0,0,0x60000020)
    data[512:516]=bytes.fromhex('83 c0 07 c3')  # add eax,7 / ret
    return data


def main():
    kit=checked_kit()
    sys.path.insert(0,str(kit/'tools/recomp'))
    import translate
    translate.configure_intrinsics({})
    out=ROOT/'build/minimal'
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'sample.exe'
        path.write_bytes(fixture())
        image=load_image(translate,path)
        options=SimpleNamespace(eager_flags=True,x87_direct=True)
        engine=translate.Translator(image,set(),options)
        lines=translate_block(translate,engine,[(4096,3),(4099,1)])
        source=Path(tmp)/'sample.cpp'
        source.write_text('#include "x86.h"\n#include "intrinsics.h"\n'+'\n'.join(lines)+'\n'+Path(__file__).with_name('driver.cpp').read_text())
        subprocess.run(['em++','-O2','-std=c++20','-I',kit/'runtime',source,'--no-entry',
                        '-sSTANDALONE_WASM','-sEXPORTED_FUNCTIONS=_evaluate','-o',out/'sample.wasm'],check=True)
    (out/'index.html').write_bytes(Path(__file__).with_name('index.html').read_bytes())


if __name__=='__main__':
    main()
