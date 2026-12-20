"""Use an actual locked PE and its exported symbol as a local fault-injection fixture."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from recompcore.release import compile_units, digest, recover_scenario
from recompcore.diagnostics import decode
from recompcore.dependencies import checked_kit
from recompcore.pe import load_image
from recompcore.translate import translate_block


def run(project):
    config=json.loads((project/'tools/recovery-fixture.json').read_text())
    exe=project/config['image']
    value=json.loads((project/config['lock']).read_text())
    for field in config['field']:
        value=value[field]
    if digest(exe)!=value:
        raise ValueError('wrong image')
    kit=checked_kit()
    sys.path.insert(0,str(kit/'tools/recomp'))
    import translate
    translate.configure_intrinsics({})
    image=load_image(translate,exe)
    mod=image.core_module
    pc=config['pc']
    rva=mod.rva(pc)
    symbol=f'fn_{pc:08x}'
    if not re.search(r'^void '+symbol+r'\(', (project/config['unit']).read_text(), re.M):
        raise ValueError('not an exported boundary')
    raw=image.data[rva:rva+6]
    if not image.is_exec(pc) or len(raw)!=6 or raw[0]!=184 or raw[-1]!=195:
        raise ValueError('fixture expects MOV EAX,imm32 followed by RET')
    expected=int.from_bytes(raw[1:5],'little')
    version=subprocess.check_output(['git','-C',root,'rev-parse','HEAD'],text=True).strip()
    driver=(root/'templates/minimal/driver.cpp').read_text().replace('fn_00401000',symbol)
    with tempfile.TemporaryDirectory() as folder:
        base=Path(folder).resolve()
        cache=base/'cache'
        original=base/'original'
        original.mkdir()
        (base/'current').symlink_to('original')
        def link(dest,body):
            src=dest/'unit.cpp'
            src.write_text('#include "x86.h"\n#include "intrinsics.h"\n'+body+'\n'+driver)
            compile_units([src],['-O2','-std=c++20','-I',kit/'runtime'],
                          [kit/'runtime/x86.h',kit/'runtime/intrinsics.h'],version,cache,
                          ['--no-entry','-sSTANDALONE_WASM','-sEXPORTED_FUNCTIONS=_evaluate'],dest/'app.wasm')
        def read(dest):
            return int(subprocess.check_output(['node','-e',
                'const x=new WebAssembly.Instance(new WebAssembly.Module(require("fs").readFileSync(process.argv[1])));console.log(x.exports.evaluate(0)>>>0)',dest/'app.wasm']))
        link(original,'void '+symbol+'(X86 *c){c->r[0]=0xffffffffu;}')
        assert read(original)==0xffffffff
        (original/'manifest.json').write_text(json.dumps(dict(module=mod.name,image=value,entries=[],fixture=True)))
        record=(dict(reason='guest fault 6',regs=[0]*8+[pc]) if config['kind']=='bf'
                else f'S3_STOP untranslated_pc {pc:08x}')
        def rebuild(old,dest,event):
            engine=translate.Translator(image,set(),SimpleNamespace(eager_flags=True,x87_direct=True))
            code=translate_block(translate,engine,[(rva,5),(rva+5,1)])
            link(dest,'\n'.join(code))
            return [rva],[rva] if read(dest)==expected else []
        def verify(dest,event):
            assert read(dest)==read(dest)==expected
            return 'fixture'
        def observe(active):
            if read(active)==expected:
                return None
            return decode(record,[mod],digest(active/'app.wasm'),'return',0)
        def repair():
            return recover_scenario(base,mod,observe,lambda addr:addr==pc,rebuild,verify,fixture=True)
        first=repair()
        objects=list(cache.glob('*.o'))
        assert first==repair() and len(objects)==2 and set(cache.glob('*.o'))==set(objects)
        print(project.name,'PE translation, relink, replay, idempotence OK')


for arg in sys.argv[1:]:
    run(Path(arg).resolve())
