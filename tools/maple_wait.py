"""Run the actual deferred and immediate object wait paths on both kernels."""
import hashlib
import os
import sys
import tempfile
import re
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DRIVER=ROOT/'tests/maple_wait.cpp'


def compare_wait(build,env,project,generated,verify=False):
    runtime=project/'tools/vendor/recomp-kit/runtime'
    legacy=(runtime/'kernel32.cpp').read_text()
    wide=(runtime/'kernel32_wide.cpp').read_text()
    startup=(project/'runtime/startup.cpp').read_text()
    inputs=[(ROOT/'runtime/wait.hpp').read_bytes(),(ROOT/'runtime/wait.cmake').read_bytes(),
            (project/'runtime/scheduler.cmake').read_bytes(),(project/'tools/recompcore.rev').read_bytes()]
    outputs=[]
    for name,source in [('reference',legacy),('candidate',generated)]:
        names=['handle_new','handle_any','handle_get','reuse_named_object','win32_close_handle',
               'k_CloseHandle','k_GetProcessHeap','k_HeapCreate','k_HeapDestroy','k_FindClose','create_event_named','create_mutex_named',
               'k_CreateEventA','k_CreateMutexA','timer_fire','object_available',
               'object_take','release_mutexes_of_locked','sched_satisfy_locked',
               'sched_wait_objects','sched_wake_all','wait_multiple_objects','k_GetExitCodeThread',
               'k_WaitForSingleObject','k_WaitForMultipleObjects','open_mutex_named']
        if name=='candidate':
            names.insert(names.index('sched_satisfy_locked'),'core_wait_probe')
            names.extend(['core_signal_waiters','k_OpenEventW'])
            allowed=startup[startup.index('if (continue_startup && (api == "CreateFileMappingA"'):].split('return true;',1)[0]
            for api,n in [('OpenEventW',3),('GetExitCodeThread',2)]:
                entry='{"KERNEL32.dll", "%s", %d, k_%s},'%(api,n,api)
                if source.count(entry)!=1 or allowed.count('api == "'+api+'"')!=1:
                    raise ValueError('missing generated wait entry '+api)
        names+=['k_CreateSemaphoreA','k_ReleaseSemaphore','k_SetEvent','k_ResetEvent','k_ReleaseMutex']
        objects,=re.findall(r'^enum HKind \{.*?^\};\s+struct HObj \{.*?^\};',source,re.M|re.S)
        (build/'objects.inc').write_text(objects+'\n')
        bodies=[]
        for fn in names:
            matches=re.findall(r'^(?:auto |void |bool |uint32_t |HObj \*)'+fn+r'\([^;{}]*\) \{.*?^\}',source,re.M|re.S)
            if len(matches)!=1:
                raise ValueError(f'{name} scheduler function changed: {fn}')
            bodies.append(matches[0])
        event,=re.findall(r'^void k_CreateEventW\(X86 \*c\) \{.*?^\}',wide,re.M|re.S)
        mutex,=re.findall(r'^static void open_mutex_ansi\(X86 \*c\)\s*\{.*?^\}',startup,re.M|re.S)
        contents='\n'.join([*bodies,event,mutex])
        inputs.extend([objects.encode(),contents.encode()])
        if verify:
            continue
        (build/f'{name}.inc').write_text(contents)
        flags=['-std=c++20','-UNDEBUG','-I',build,DRIVER]
        if name=='candidate':
            flags.append('-DCANDIDATE')
        for compiler,options,command in [('c++',[],[build/'wait']),
                ('em++',['-sENVIRONMENT=node'],['node',build/'wait.js'])]:
            subprocess.run([compiler,*flags,*options,'-o',command[-1]],check=True,env=env,cwd=build)
            outputs.append(subprocess.check_output(command,timeout=30,cwd=build,env=env))
            print(name,compiler,'object waits passed',file=sys.stderr,flush=True)
    if not verify and (len(set(outputs))!=1 or not outputs[0]):
        raise ValueError('native and Wasm wait return states differ')
    return dict(bodies=hashlib.sha256(b'\0'.join(inputs)).hexdigest(),
                test=hashlib.sha256(DRIVER.read_bytes()).hexdigest(),
                extractor=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())


def run(project,verify=False):
    pin=(project/'tools/recompcore.rev').read_text().strip()
    for path in ('wait.hpp','wait.cmake'):
        if not re.fullmatch('[a-f0-9]{40}',pin) or subprocess.check_output(
                ['git','show',pin+':runtime/'+path],cwd=ROOT)!=(ROOT/'runtime'/path).read_bytes():
            raise ValueError('Core wait implementation differs from ReMaple pin: '+path)
    # Run the real consumer configuration with a small target graph. No access
    # to the consumer's cached flags or objects is required.
    with tempfile.TemporaryDirectory(prefix='core-wait-contract-') as tmp:
        folder=Path(tmp).resolve()
        env=dict(os.environ,TMPDIR=str(folder),EMCC_CORES='1',BINARYEN_CORES='1',
                 RECOMP_CORE_ROOT=str(ROOT),PYTHONDONTWRITEBYTECODE='1')
        (folder/'kernel32.cpp').touch()
        (folder/'CMakeLists.txt').write_text('''cmake_minimum_required(VERSION 3.24)
project(WaitContract NONE)
set(EMSCRIPTEN ON)
add_custom_target(recomp_runtime SOURCES kernel32.cpp)
add_custom_target(recomp_runtime_testing SOURCES kernel32.cpp)
include("${PROJECT_RUNTIME}/scheduler.cmake")
''')
        subprocess.run(['cmake','-S',folder,'-B',folder/'build',
                        '-DPROJECT_RUNTIME='+str(project/'runtime'),
                        '-DPOP_ROOT='+str(project/'tools/vendor/recomp-kit'),
                        '-DPython3_EXECUTABLE='+sys.executable],env=env,check=True,stdout=subprocess.DEVNULL)
        source=(folder/'build/generated/s4_kernel32.cpp').read_text()
        if ('core_tls_mutex' in source or source.count('core_try_wait(')!=2
                or 'if (!core_valid_wait_handles(handles_, count)) {' not in source):
            raise ValueError('unrecognized fresh ReMaple wait profile')
        hashes=compare_wait(folder,env,project,source,verify)
        if not verify and hashes!=run(project,True):
            raise ValueError('wait fixture changed during test')
        return hashes
