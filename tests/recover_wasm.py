"""Use an actual locked PE and its exported symbol as a local fault-injection fixture."""
import base64
import json
from chrome import browser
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
        injection=None
        def link(dest,body):
            src=dest/'unit.cpp'
            dispatch = f'if(pc=={pc}u){{{symbol}(&cpu);return cpu.r[R_EAX];}}' if body else ''
            main=driver.replace(f'{symbol}(&cpu);',dispatch+' missing=pc;').replace(
                'uint32_t evaluate(uint32_t n)', 'uint32_t evaluate(uint32_t pc, uint32_t n=0)')
            src.write_text('#include "x86.h"\n#include "intrinsics.h"\n'+body+
                           '\nstatic uint32_t missing;\nextern "C" uint32_t fault(){return missing;}\n'+main)
            if injection=='compile':
                src.write_text('#error injected compile failure\n')
            exports='_evaluate,_fault'+(',_missing_export' if injection=='link' else '')
            compile_units([src],['-O2','-std=c++20','-I',kit/'runtime'],
                          [kit/'runtime/x86.h',kit/'runtime/intrinsics.h'],version,cache,
                          ['--no-entry','-sSTANDALONE_WASM','-sEXPORTED_FUNCTIONS='+exports],dest/'app.wasm')
        def read(dest):
            return json.loads(subprocess.check_output(['node','-e',
                'const x=new WebAssembly.Instance(new WebAssembly.Module(require("fs").readFileSync(process.argv[1]))).exports;'
                'console.log(JSON.stringify([x.evaluate(+process.argv[2])>>>0,x.fault()>>>0]))',
                dest/'app.wasm',str(pc)],timeout=10))
        link(original,'')
        assert read(original)==[0,pc]
        (original/'manifest.json').write_text(json.dumps(dict(module=mod.name,image=value,entries=[],fixture=True)))
        def rebuild(old,dest,event):
            engine=translate.Translator(image,set(),SimpleNamespace(eager_flags=True,x87_direct=True))
            code=translate_block(translate,engine,[(rva,5),(rva+5,1)])
            link(dest,'\n'.join(code))
            return [rva],[rva] if read(dest)==[expected,0] else []
        def verify(dest,event):
            assert read(dest)==read(dest)==[expected,0]
            if use_browser:
                script=(root/'web/scenarios.mjs').read_text().replace('export async','async')
                script+='\n'+(root/'tests/replay_browser.js').read_text()
                from recompcore.candidate import check_replay
                rows=browser(script,scene=event.scenario,seed=event.seed,data=base64.b64encode((dest/'app.wasm').read_bytes()).decode(),
                              expected=expected,injection=injection,sha=digest(dest/'app.wasm'),pc=pc)
                check_replay(rows,event.scenario,event.seed,event.step,digest(dest/'app.wasm'))
                return 'browser'
            return 'fixture'
        def observe(active):
            result,target=read(active)
            if not target:
                if result!=expected:
                    raise ValueError('wrong result')
                return None
            record=(dict(reason='guest fault 6',regs=[0]*8+[target]) if config['kind']=='bf'
                    else f'S3_STOP untranslated_pc {target:08x}')
            return decode(record,[mod],digest(active/'app.wasm'),'return',0)
        def repair():
            return recover_scenario(base,mod,observe,lambda addr:addr==pc,rebuild,verify,fixture=not use_browser)
        if failures:
            before=[digest(original/name) for name in ('app.wasm','manifest.json')]
            for injection in ('compile','link','timeout','pixel','worker','close'):
                try:
                    repair()
                except subprocess.CalledProcessError as err:
                    if err.cmd[0]!='em++' or injection!=('compile' if '-c' in err.cmd else 'link'):
                        raise
                except RuntimeError as err:
                    reason={'timeout':'Error: timeout','pixel':'Error: assertion failed at step 0',
                            'worker':'injected worker failure','close':'warm close timeout'}
                    if injection not in reason or reason[injection] not in str(err):
                        raise
                else:
                    raise AssertionError('unexpected publication after '+injection)
                assert (base/'current').resolve()==original
                assert [digest(original/name) for name in ('app.wasm','manifest.json')]==before
                assert not list(base.glob('release-*'))
            injection=None
            print(project.name,'compile/link/timeout/pixel/worker/close rollback OK')
        first=repair()
        objects=list(cache.glob('*.o'))
        assert first==repair() and len(objects)==2 and set(cache.glob('*.o'))==set(objects)
        print(project.name,'PE translation, relink, replay, idempotence OK')


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser', action='store_true')
    parser.add_argument('--failures', action='store_true',help='include Chrome and inject rollback failures')
    parser.add_argument('projects',type=Path,nargs='+')
    args=parser.parse_args()
    failures=args.failures
    use_browser=args.browser or failures
    for project in args.projects:
        run(project.resolve())
