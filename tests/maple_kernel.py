"""Configure an isolated source build and compile only the changed Wasm units."""
from pathlib import Path
import os
import json
import shlex
import shutil
import re
import subprocess
import sys
import tempfile

root=Path(__file__).resolve().parents[1]
project=Path(sys.argv[1]).resolve()
src=project/'generated/v083'
heap='--heap' in sys.argv
if heap and (set(sys.argv[2:])-{'--heap','--browser'}):
    raise ValueError('use --heap alone or with --browser')
default_wait='--default-wait' in sys.argv
if default_wait and ('--wait' not in sys.argv or '--compare-wait' not in sys.argv):
    raise ValueError('--default-wait requires --wait --compare-wait')
options=[] if default_wait else ['-DV083_CORE_TLS=ON',
    '-DV083_CORE_WAIT=ON' if '--wait' in sys.argv else '-DV083_CORE_WAIT=OFF']
if heap:
    options=['-DV083_CORE_HEAP=ON','-DV083_CORE_WAIT=ON','-DV083_CORE_TLS=OFF']
env=dict(os.environ,RECOMP_CORE_ROOT=str(root),PYTHONDONTWRITEBYTECODE='1')
with tempfile.TemporaryDirectory() as folder:
    build=Path(folder).resolve()
    env.update(TMPDIR=str(build),EMCC_CORES='1',BINARYEN_CORES='1')
    subprocess.run(['emcmake','cmake','-S',project/'runtime','-B',build,'-G','Ninja',
                    '-DCMAKE_EXPORT_COMPILE_COMMANDS=ON','-DREMAPLE_SOURCE_BUILD=ON',f'-DS3_GAME_DIR={src}/wasm',f'-DSEED_DIR={src}/src',
                    '-DV083_STRICT_AOT=OFF','-DV083_SIZE_TRIAL=OFF','-DV083_WRITE_GUARD=OFF',
                    '-DS4_NATIVE_MEDIA=OFF',*options,'-DCMAKE_C_FLAGS=-pthread',
                    '-DCMAKE_CXX_FLAGS=-pthread -fwasm-exceptions -Wno-error'],env=env,check=True)
    if heap:
        commands=json.loads((build/'compile_commands.json').read_text())
        for target in ('recomp_runtime','recomp_runtime_testing'):
            sources=[Path(row['file']) for row in commands
                     if target+'.dir/' in row['command'] and Path(row['file']).name=='memory.cpp']
            if sources!=[build/'generated/memory.cpp']:
                raise ValueError((target,sources))
    kernel=build/'generated/s4_kernel32.cpp'
    paired='--tls-paired' in sys.argv
    trace='--tls-calls' in sys.argv or paired
    clear='--reference-clear' in sys.argv
    compare_wait_only='--compare-wait' in sys.argv
    resume='--resume-wait' in sys.argv
    peer='--peer-wait' in sys.argv
    if peer and (not compare_wait_only or resume):
        raise ValueError('--peer-wait requires --compare-wait without --resume-wait')
    if resume and not compare_wait_only:
        raise ValueError('--resume-wait requires --compare-wait')
    if compare_wait_only and (trace or '--wait' not in sys.argv or '--browser' not in sys.argv):
        raise ValueError('--compare-wait requires --browser --wait without TLS tracing')
    if paired and ('--tls-calls' in sys.argv or not clear):
        raise ValueError('use --tls-paired with --reference-clear, separately from raw --tls-calls')
    if clear and not trace:
        raise ValueError('--reference-clear requires --tls-calls')
    if trace:
        from tls_trace import instrument,clear_reference,shadow_getters,shadow_mutations
        if '--browser' not in sys.argv:
            raise ValueError('--tls-calls requires --browser')
        code=kernel.read_text()
        legacy=(project/'tools/vendor/recomp-kit/runtime/kernel32.cpp').read_text()
        kernel.write_text(instrument(shadow_mutations(shadow_getters(code,legacy),legacy)))
    if compare_wait_only:
        from wait_trace import instrument_wait,resume_fixture,peer_fixture
        def observed(source):
            instrumented=instrument_wait(source)
            if peer: return peer_fixture(instrumented)
            return resume_fixture(instrumented) if resume else instrumented
        code=kernel.read_text()
        kernel.write_text(observed(code))
    if heap and '--browser' in sys.argv:
        from maple_heap import instrument as heap_probe
        code=kernel.read_text()
        kernel.write_text(heap_probe(code))
    commands=json.loads((build/'compile_commands.json').read_text())
    objects=[]
    suffixes=['recomp_runtime.dir/__/generated/s4_kernel32.cpp.o','v083-startup.dir/startup.cpp.o']
    if '--browser' in sys.argv:
        suffixes+=['v083-startup.dir/nls.cpp.o','backends/audio/miles.cpp.o']
    if heap:
        suffixes.append('recomp_runtime.dir/__/generated/memory.cpp.o')
    for suffix in suffixes:
        entry, = [x for x in commands if x['output'].endswith(suffix)]
        objects.append(entry['output'])
        args=shlex.split(entry['command'])
        if (trace or compare_wait_only) and suffix.endswith('/startup.cpp.o'):
            from tls_trace import track_inputs
            original=project/'runtime/startup.cpp'
            copy=build/'startup.cpp'
            from wait_trace import flush_waits
            copy.write_text((flush_waits if compare_wait_only else track_inputs)(original.read_text()))
            args[args.index(str(original))]=str(copy)
            args[1:1]=['-iquote',str(original.parent)]
        subprocess.run(args,cwd=entry['directory'],env=env,check=True)
    if trace or compare_wait_only or (heap and '--browser' in sys.argv):
        kernel.write_text(code)
    code=kernel.read_text()
    if '--wait' in sys.argv and ('if (!core_valid_wait_handles(handles_, count)) {' not in code
            or code.count('core_try_wait(')!=2):
        raise ValueError('missing preflight, initial wait or deferred wait')
    if "--wait" in sys.argv:
        sys.path.insert(0,str(root))
        from tools.maple_wait import compare_wait
        compare_wait(build,env,project,code)
    if heap:
        from maple_heap import exercise
        result=exercise(build,env,True)
    elif default_wait:
        cache=(build/'CMakeCache.txt').read_text().splitlines()
        for option in ['TLS:BOOL=OFF','WAIT:BOOL=ON','WINMM:BOOL=ON']:
            if 'V083_CORE_'+option not in cache:
                raise ValueError('unexpected default '+option)
        if 'core_tls_mutex' in code:
            raise ValueError('unexpected TLS migration')
        print('fresh Wasm configuration: WAIT and WINMM on, legacy TLS',flush=True)
    else:
        def extract(signature):
            matches=re.findall('^'+re.escape(signature)+r' \{.*?^\}',code,re.M|re.S)
            if len(matches)!=1:
                raise ValueError('unexpected TLS function '+signature)
            return matches[0]
        state='std::atomic<bool> g_tls_used[TLS_SLOTS]{};\nstd::mutex core_tls_mutex;'
        if code.count(state)!=1:
            raise ValueError('missing TLS state')
        functions=[extract(s) for s in ['void set_last_error(uint32_t code)','uint32_t get_last_error()',
            'uint32_t tls_reserve_slot()', 'void tls_clear_slot_everywhere(uint32_t i)',
            'void k_TlsAlloc(X86 *c)','void k_TlsFree(X86 *c)','void k_TlsGetValue(X86 *c)',
            'void k_TlsSetValue(X86 *c)','bool kf_TlsGetValue(X86 *c)','bool kf_TlsSetValue(X86 *c)']]
        (build/'tls.inc').write_text(state+'\n'+'\n'.join(functions))
        flags=['-std=c++20','-pthread','-UNDEBUG','-I',build,'-I',project/'tools/vendor/recomp-kit/runtime',
               root/'tests/tls_driver.cpp']
        for compiler,options,command in [('c++',[],[build/'native']),
                ('em++',['-sENVIRONMENT=node','-sPTHREAD_POOL_SIZE=1'],['node',build/'test.js'])]:
            subprocess.run([compiler,*flags,*options,'-o',command[-1]],check=True,env=env,cwd=build)
            subprocess.run(command,check=True,timeout=30,cwd=build)

    if '--browser' in sys.argv or heap:
        from maple_browser import compare
        # Keep the media, NLS and startup code identical in both links.
        # Reconfigure just the private tree and build a control kernel with only
        # the selected switch disabled, using the same compiler arguments.
        control=build/'control'
        for obj in objects:
            (control/obj).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(build/obj,control/obj)
        subprocess.run(['emcmake','cmake','-S',project/'runtime','-B',build,
                        '-DV083_CORE_HEAP=OFF' if heap else
                        '-DV083_CORE_WAIT=OFF' if compare_wait_only else '-DV083_CORE_TLS=OFF'],
                       check=True,env=env)
        if heap:
            if exercise(build,env,False)!=result:
                raise ValueError('valid heap operations differ across kernels')
            if '--browser' not in sys.argv:
                rejected=subprocess.run(['emcmake','cmake','-S',project/'runtime','-B',build,
                    '-DV083_CORE_HEAP=ON','-DV083_CORE_WAIT=OFF'],env=env,
                    stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
                if not rejected.returncode or 'V083_CORE_HEAP requires checked heap handles' not in rejected.stdout:
                    raise ValueError(rejected.stdout[-1000:])
                sys.exit(0)
            kernel.write_text(heap_probe(kernel.read_text()))
        if compare_wait_only:
            reference=kernel.read_text()
            if ('core_tls_mutex' in reference)==default_wait or 'core_try_wait(' in reference or 'core_signal_waiters(' in reference:
                raise ValueError('wait control did not preserve TLS or restore the original waits')
            kernel.write_text(observed(reference))
        elif 'core_tls_mutex' in kernel.read_text():
            raise ValueError('TLS switch did not restore the reference kernel')
        if trace:
            reference=kernel.read_text()
            if clear:
                print('test control: legacy TlsGetValue clears LastError on success',flush=True)
                reference=clear_reference(reference)
            kernel.write_text(instrument(reference))
        for obj in ([objects[0],objects[-1]] if heap else objects[:1]):
            entry,=[x for x in commands if x['output']==obj]
            args=shlex.split(entry['command'])
            args[args.index('-o')+1]=str(control/obj)
            subprocess.run(args,cwd=entry['directory'],env=env,check=True)
        compare(project,build,objects,os.environ.get('MAPLE_EVENTS'),
                reference_dir=control,replay_clock=True,tls_calls=trace,paired_inputs=paired,
                wait_calls=compare_wait_only,resume=resume,peer=peer,heap=heap)
