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
policy='--tls-policy' in sys.argv
if policy and set(sys.argv[2:])!={'--browser','--wait','--tls-policy'}:
    raise ValueError('use --tls-policy with --browser --wait only')
heap='--heap' in sys.argv
if heap and (set(sys.argv[2:])-{'--heap','--browser'}):
    raise ValueError('use --heap alone or with --browser')
default_wait='--default-wait' in sys.argv
if default_wait and ('--wait' not in sys.argv or '--compare-wait' not in sys.argv):
    raise ValueError('--default-wait requires --wait --compare-wait')
# Keep wait-only and TLS comparisons independent of the new heap default.
options=['-DV083_CORE_HEAP=OFF','-DV083_CORE_TLS=OFF'] if default_wait else ['-DV083_CORE_HEAP=OFF','-DV083_CORE_TLS=ON',
    '-DV083_CORE_WAIT=ON' if '--wait' in sys.argv else '-DV083_CORE_WAIT=OFF']
if heap:
    options=[]
if policy:
    options=[]
env=dict(os.environ,RECOMP_CORE_ROOT=str(root),PYTHONDONTWRITEBYTECODE='1')
with tempfile.TemporaryDirectory() as folder:
    build=Path(folder).resolve()
    env.update(TMPDIR=str(build),EMCC_CORES='1',BINARYEN_CORES='1')
    from maple_config import configure
    configure(project,build,env,options)
    if heap:
        commands=json.loads((build/'compile_commands.json').read_text())
        cache=(build/'CMakeCache.txt').read_text().splitlines()
        for setting in ('HEAP:BOOL=ON','WAIT:BOOL=ON','TLS:BOOL=ON','WINMM:BOOL=ON'):
            if 'V083_CORE_'+setting not in cache:
                raise ValueError('unexpected fresh Wasm configuration '+setting)
        for target in ('recomp_runtime','recomp_runtime_testing'):
            sources=[Path(row['file']) for row in commands
                     if target+'.dir/' in row['command'] and Path(row['file']).name=='memory.cpp']
            if sources!=[build/'generated/memory.cpp']:
                raise ValueError((target,sources))
    kernel=build/'generated/s4_kernel32.cpp'
    paired='--tls-paired' in sys.argv
    trace='--tls-calls' in sys.argv or paired or policy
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
        suffixes+=['v083-startup.dir/nls.cpp.o','backends/audio/miles.cpp.o',
                   'recomp_runtime.dir/__/generated/oleaut32.cpp.o']
    if policy:
        cache=(build/'CMakeCache.txt').read_text().splitlines()
        for option in ('TLS','WAIT','HEAP','WINMM'):
            if 'V083_CORE_'+option+':BOOL=ON' not in cache:
                raise ValueError('missing '+option)
    if '--browser' in sys.argv:
        suffixes+=['recomp_runtime.dir/__/generated/s6_user32_vcl.cpp.o',
                   'v083-startup.dir/clipboard.cpp.o','/generated/s4_waveout.cpp.o',
                   'recomp_runtime.dir/__/generated/crt_cpp.cpp.o',
                   'recomp_runtime.dir/__/generated/crt_stdio.cpp.o',
                   'recomp_runtime.dir/__/generated/msvc_eh.cpp.o','import-policy.cpp.o']
    if heap or policy:
        suffixes.append('recomp_runtime.dir/__/generated/kernel32_wide.cpp.o')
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
        if policy:
            # The wait fixture extracts HeapCreate/Destroy without the private
            # heap allocator. Use its dedicated wait configuration for this test.
            from tools.maple_wait import run
            run(project)
        else:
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
        print('wait comparison with HEAP off, WAIT and WINMM on, legacy TLS',flush=True)
    else:
        sys.path.insert(0,str(root))
        from tools.maple_wait import compare_tls
        compare_tls(build,env,project,code)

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
            # WAIT selects the public thread-handle adapters in startup.cpp.
            # Recompile the same instrumented source using the control flags.
            control_commands=json.loads((build/'compile_commands.json').read_text())
            start,=[x for x in control_commands if x['output']==objects[1]]
            recompile=shlex.split(start['command'])
            if any('V083_CORE_OBJECTS' in arg for arg in recompile):
                raise ValueError('legacy wait control still uses Core aliases')
            recompile[recompile.index(str(original))]=str(copy)
            recompile[1:1]=['-iquote',str(original.parent)]
            recompile[recompile.index('-o')+1]=str(control/objects[1])
            subprocess.run(recompile,cwd=start['directory'],check=True,env=env)
            reference=kernel.read_text()
            if ('core_tls_mutex' in reference)==default_wait or 'core_try_wait(' in reference or 'core_signal_waiters(' in reference:
                raise ValueError('wait control did not preserve TLS or restore the original waits')
            kernel.write_text(observed(reference))
        elif heap:
            if 'core_tls_mutex' not in kernel.read_text():raise ValueError('heap comparison lost TLS')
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
        corrected=None
        if policy:
            kernel.write_text(instrument(clear_reference(reference)))
            corrected=build/'clear-kernel.o'
            args[args.index('-o')+1]=str(corrected)
            subprocess.run(args,cwd=entry['directory'],env=env,check=True)
        compare(project,build,objects,os.environ.get('MAPLE_EVENTS'),corrected_tls=corrected,
                reference_dir=control,replay_clock=True,tls_calls=trace,paired_inputs=paired,
                wait_calls=compare_wait_only,resume=resume,peer=peer,heap=heap)
