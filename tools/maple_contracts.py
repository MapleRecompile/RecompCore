"""One isolated correctness pass over the consumer's existing guest ABI harnesses."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import shlex
import sys
from tempfile import TemporaryDirectory

SUITES='contracts hot registration system io compat ui factory gdi network input sound graphics throw waveout nls intro wait heap'.split()


def winmm_registration(project,kit):
    """Compile the consumer table and the pinned late-registration path together."""
    imports=(kit/'runtime/imports.cpp').read_text()
    misc=(kit/'runtime/misc.cpp').read_text()
    miles=(project/'backends/audio/miles.cpp').read_text()
    startup=(project/'runtime/startup.cpp').read_text()
    install='imports_register(winmm_devices, sizeof winmm_devices / sizeof winmm_devices[0]);'
    legacy='{"WINMM.dll", "mixerOpen", 6, m_mixerNoDriver}'
    gate='#if V083_CORE_WINMM\n    '+install+'\n#else\n    imports_register(winmm_devices, 1);\n#endif'
    if (miles.split('void s4_start_miles_output(',1)[1].count(gate)!=1 or
            'winmm_devices[] = {\n    {"winmm.dll", "mixerOpen", 5, mixer_no_driver}' not in miles or
            startup.count('s4_start_miles_output(nullptr);')!=1 or misc.count(legacy)!=1):
        raise ValueError('WinMM registration changed')
    def function(source,signature):
        start=source.index(signature)
        return source[start:source.index('\n}',start)+2]
    parts=[function(imports,s) for s in ('std::map<std::string, ImportShim> &registry()',
        'std::set<std::string> &registered_dlls()', 'std::string lower_dll(', 'std::string key_of(',
        'void imports_register(')]
    devices=[]
    for api,words in re.findall(r'\{"winmm.dll", "(\w+)", (\d+),',miles):
        if api=='mixerOpen':
            continue
        stub=f'{{"WINMM.dll", "{api}", {words}, nullptr}}'
        if misc.count(stub)!=1:
            raise ValueError('unexpected WinMM stub '+api)
        devices.append(stub)
    parts.append('const ImportShim legacy_devices[] = {'+','.join(devices)+'};')
    parts.extend([function(misc,'void m_mixerNoDriver('),'const ImportShim legacy='+legacy+';',
                  miles[miles.index('void mixer_no_driver('):miles.index('void enumerate_default_sound(')],
                  'void install(){binding::'+install+'}'])
    return '\n'.join(parts).encode()


def run(project,suite,verify=False):
    if suite=='heap':
        import runpy
        driver=Path(__file__).resolve().parents[1]/'tests/maple_heap.py'
        return runpy.run_path(str(driver))['contract'](project,verify)
    if suite=='wait':
        if __package__:
            from .maple_wait import run as wait_contract
        else:
            from maple_wait import run as wait_contract
        return wait_contract(project,verify)
    tools=project/'tools/s8'
    src=tools/(suite+'.test.cpp')
    extractor='contract_sources.py'
    flags=['--'+suite] if suite!='contracts' else []
    if suite in ('ui','factory','io','registration'):
        extractor=suite+'_sources.py'
        flags=[]
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',BINARYEN_CORES='1')
    if suite=='waveout':
        src=Path(__file__).resolve().parents[1]/'tests/waveout.cpp'
        kit=project/'tools/vendor/recomp-kit'
        files={Path(name).name:(kit/name).read_bytes() for name in (
            'dx/waveout.cpp','runtime/imports.h','runtime/guest.h','runtime/x86.h','dx/host_api.h')}
    elif suite=='nls':
        core=Path(__file__).resolve().parents[1]
        src=core/'tests/nls_guest.cpp'
        header=(core/'runtime/nls_datetime.hpp').read_bytes()
        if header!=(project/'runtime/nls_datetime.hpp').read_bytes():
            raise ValueError('outdated calendar implementation')
        files={'nls_datetime.hpp':header}
    elif suite=='intro':
        src=Path(__file__).resolve().parents[1]/'tests/intro.cpp'
        source=(project/'runtime/resources/lazy-wz.cpp').read_bytes()
        entry=source[source.index(b'X86 *s6_intro_worker;'):source.index(b'// Let the foreground')]
        join=source[source.index(b'static void s6_join_intro_wz('):source.index(b'void s5_enable_lazy_wz(')]
        files={'intro-bodies.inc':entry+join}
    elif suite=='throw':
        source=(project/'tools/vendor/recomp-kit/runtime/msvc_eh.cpp').read_bytes()
        files={'throw-'+name+'.inc':source[source.index(begin):source.index(end)]
               for name,begin,end in [('entry',b'void throw_exception(',b'void pass('),
                                      ('types',b'struct Exception {',b'struct State {')]}
    else:
        name='contract' if suite=='contracts' else suite
        files={name+'-bodies.inc':subprocess.check_output(
            [sys.executable,'-B',tools/extractor,*flags],cwd=project,env=env)}
    if suite=='waveout':
        files['winmm-bodies.inc']=winmm_registration(project,kit)
    if suite=='io':
        header=(Path(__file__).resolve().parents[1]/'runtime/readonly_files.hpp').read_bytes()
        if header!=(project/'runtime/readonly_files.hpp').read_bytes() or header.removeprefix(b'#pragma once') not in files['io-bodies.inc']:
            raise ValueError('read-only file handlers differ from Core or are absent from fixture')
    if not all(code.strip() for code in files.values()):
        raise ValueError('empty guest fixture')
    hashes=dict(bodies=hashlib.sha256(b'\0'.join(files.values())).hexdigest(),
                test=hashlib.sha256(src.read_bytes()).hexdigest())
    with TemporaryDirectory(prefix='core-abi-') as tmp:
        env['TMPDIR']=tmp
        env['EMCC_CORES']='1'
        folder=Path(tmp)
        (folder/"tools/bin/s8/semantics").mkdir(parents=True)
        for name,data in files.items():
            if name.endswith('.inc'):
                (folder/name).write_bytes(data)
        options=['-std=c++20','-UNDEBUG','-iquote',folder,'-iquote',tools]
        for base in ['backends','tools/bin/s3/gen','tools/vendor/recomp-kit/runtime',
                     'tools/vendor/recomp-kit','runtime','platforms/wasm']:
            options.extend(['-I',project/base])
        options.append(src)
        if suite in ('compat','io','nls'):
            options.extend(['-I',project/'tools/bin/s8/current-guard/build/generated'])
        if suite=='sound':
            options.extend([project/'tools/bin/s7/build/generated/s7_mixer.cpp',
                            project/'tools/vendor/recomp-kit/host/audio_math.cpp',
                            '-I',project/'tools/vendor/recomp-kit/host/audio'])
        # Hash project inputs from both preprocessing paths, including .inc
        # implementations and separately linked mixer translation units.
        dependencies={}
        core=Path(__file__).resolve().parents[1]
        wasm=['-fwasm-exceptions','-sALLOW_MEMORY_GROWTH','-sENVIRONMENT=node','-sNODERAWFS']
        if suite=='io':
            # copy_file_named has a 64 KiB local buffer. Use the consumer stack.
            stack='-sSTACK_SIZE=16777216'
            if stack not in (project/'platforms/wasm/target.cmake').read_text().split():
                raise ValueError('ReMaple guest stack changed')
            wasm.append(stack)
            hashes['stack_bytes']=16777216
        for compiler in (['c++'],['em++','-fwasm-exceptions']):
            rules=subprocess.check_output([*compiler,*options,'-MM','-MT','test'],
                                          cwd=folder,env=env,text=True,timeout=120)
            for rule in rules.replace(chr(92)+'\n',' ').splitlines():
                if not rule.startswith('test:'):
                    raise ValueError('unexpected dependency rule '+rule)
                for name in shlex.split(rule[5:]):
                    path=(folder/name).resolve(strict=True)
                    for prefix,root in [('maple',project),('core',core)]:
                        if path.is_relative_to(root):
                            key=prefix+'/'+path.relative_to(root).as_posix()
                            dependencies[key]=hashlib.sha256(path.read_bytes()).hexdigest()
                            break
        if not dependencies:
            raise ValueError('empty project dependencies '+suite)
        hashes['inputs']=hashlib.sha256(json.dumps(dependencies,sort_keys=True).encode()).hexdigest()
        if verify:
            return hashes
        def check(*cmd):
            subprocess.run(cmd,cwd=folder,env=env,check=True,timeout=120,stdout=sys.stderr)
        check('c++',*options,'-o','native')
        check('./native')
        check('em++',*options,*wasm,'-o','guest.js')
        check('node','guest.js')
    print(suite,'native + wasm OK',file=sys.stderr,flush=True)
    if hashes!=run(project,suite,verify=True):
        raise ValueError('fixture changed during test '+suite)
    return hashes


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('--suite',choices=SUITES,action='append')
    parser.add_argument('--report',type=Path)
    parser.add_argument('--verify',type=Path)
    args=parser.parse_args()
    if args.verify:
        expected=json.loads(args.verify.read_text())
        for name,evidence in expected.items():
            if name not in SUITES or run(args.project.resolve(),name,True)!=evidence:
                raise ValueError('stale evidence '+name)
        sys.exit(0)
    data={name:run(args.project.resolve(),name) for name in args.suite or SUITES}
    if args.report:
        args.report.write_text(json.dumps(data,sort_keys=True,indent=2)+'\n')
