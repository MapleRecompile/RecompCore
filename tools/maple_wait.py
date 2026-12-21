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
    inputs=[(ROOT/'runtime/thread-handles.cmake').read_bytes(),(ROOT/'runtime/wait.hpp').read_bytes(),(ROOT/'runtime/wait.cmake').read_bytes(),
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
            names.extend(['core_signal_waiters','k_OpenEventW','core_root','core_worker_object',
                          'core_finish_worker','core_duplicate_handle','core_priority_target',
                          'k_CreateThread','k_ResumeThread','k_SuspendThread'])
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
        if name=='candidate':
            for handler in ('duplicate_current_thread','set_media_thread_priority'):
                body,=re.findall(r'^static void '+handler+r'\(X86 \*c\)\s*\{.*?^\}',startup,re.M|re.S)
                if '#ifdef V083_CORE_OBJECTS' not in body:
                    raise ValueError('missing handle route '+handler)
                bodies.append(body)
        contents='\n'.join([*bodies,event,mutex])
        inputs.extend([objects.encode(),contents.encode()])
        if verify:
            continue
        (build/f'{name}.inc').write_text(contents)
        flags=['-std=c++20','-UNDEBUG','-I',build,DRIVER]
        if name=='candidate':
            flags.extend(['-DCANDIDATE','-DV083_CORE_OBJECTS'])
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


def run(project,verify=False,*,tls=False):
    if (project/'runtime/thread-handles.cmake').read_bytes()!=(ROOT/'runtime/thread-handles.cmake').read_bytes():
        raise ValueError('different Core thread handle adapter')
    pin=(project/'tools/recompcore.rev').read_text().strip()
    for path in ('wait.hpp','wait.cmake','tls.cmake'):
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
        def configure(name,*options):
            build=folder/name
            subprocess.run(['cmake','-S',folder,'-B',build,
                            '-DPROJECT_RUNTIME='+str(project/'runtime'),
                            '-DPOP_ROOT='+str(project/'tools/vendor/recomp-kit'),
                            '-DPython3_EXECUTABLE='+sys.executable,*options],
                           env=env,check=True,stdout=subprocess.DEVNULL)
            return (build/'generated/s4_kernel32.cpp').read_text()
        source=configure('build')
        if tls and not verify:
            if configure('build')!=source:
                raise ValueError('TLS default changed on reconfigure')
            for old in (configure('rollback','-DV083_CORE_TLS=OFF'),configure('rollback'),
                        configure('rollback','-UV083_CORE_TLS')):
                if ('core_tls_mutex' in old or old.count('core_try_wait(')!=2
                        or 'set_eax(c, i < TLS_SLOTS ? rd32(cur_tls_base() + 4 * i) : 0);' not in old):
                    raise ValueError('TLS opt-out or old cache did not preserve legacy reads')
            if configure('rollback','-DV083_CORE_TLS=ON')!=source:
                raise ValueError('TLS opt-in did not restore the fresh configuration')
        if ('core_tls_mutex' not in source or source.count('core_try_wait(')!=2
                or 'if (!core_valid_wait_handles(handles_, count)) {' not in source):
            raise ValueError('unrecognized fresh ReMaple wait profile')
        hashes=(compare_tls if tls else compare_wait)(folder,env,project,source,verify)
        if not verify and hashes!=run(project,True,tls=tls):
            raise ValueError('kernel fixture changed during test')
        return hashes


def compare_tls(build,env,project,code,verify=False):
    def extract(signature):
        matches=re.findall('^'+re.escape(signature)+r' \{.*?^\}',code,re.M|re.S)
        if len(matches)!=1:
            raise ValueError('unexpected TLS function '+signature)
        return matches[0]
    state='std::atomic<bool> g_tls_used[TLS_SLOTS]{};\nstd::mutex core_tls_mutex;'
    if code.count(state)!=1:
        raise ValueError('missing TLS state')
    cell,=re.findall(r'^__thread uint32_t g_last_error = 0;$',code,re.M)
    functions=[extract(s) for s in ['void k_GetLastError(X86 *c)','void k_SetLastError(X86 *c)',
        'void set_last_error(uint32_t code)','uint32_t get_last_error()',
        'uint32_t tls_reserve_slot()', 'void tls_clear_slot_everywhere(uint32_t i)',
        'void k_TlsAlloc(X86 *c)','void k_TlsFree(X86 *c)','void k_TlsGetValue(X86 *c)',
        'void k_TlsSetValue(X86 *c)','bool kf_TlsGetValue(X86 *c)','bool kf_TlsSetValue(X86 *c)']]
    (build/'tls.inc').write_text(cell+'\n'+state+'\n'+'\n'.join(functions))
    for api,words in [('GetLastError',0),('SetLastError',1)]:
        if code.count('{"KERNEL32.dll", "%s", %d, k_%s},'%(api,words,api))!=1:
            raise ValueError('unexpected LastError registration '+api)
    for api,words in [('Alloc',0),('GetValue',1),('SetValue',2),('Free',1)]:
        entry='{"KERNEL32.dll", "Tls%s", %d, k_Tls%s},'%(api,words,api)
        fast='{"KERNEL32.dll", "Tls%s", kf_Tls%s},'%(api,api)
        if code.count(entry)!=1 or code.count(fast)!=int(api in ('GetValue','SetValue')):
            raise ValueError('unexpected TLS registration '+api)
    files=[build/'tls.inc',Path(__file__),ROOT/'runtime/tls.cmake',ROOT/'web/win32.mjs',
           project/'runtime/scheduler.cmake',project/'tools/vendor/recomp-kit/runtime/imports.h',
           *(ROOT/'tests'/name for name in ['tls_driver.cpp','tls_steps.inc','tls_steps.mjs'])]
    hashes={file.name:hashlib.sha256(file.read_bytes()).hexdigest() for file in files}
    if verify:return hashes
    subprocess.run(['node',ROOT/'tests/tls_steps.mjs'],check=True,env=env,cwd=build)
    flags=['-std=c++20','-pthread','-UNDEBUG','-I',build,'-I',project/'tools/vendor/recomp-kit/runtime',
           ROOT/'tests/tls_driver.cpp']
    for compiler,options,command in [('c++',[],[build/'native']),
            ('em++',['-sENVIRONMENT=node','-sPTHREAD_POOL_SIZE=1'],['node',build/'test.js'])]:
        subprocess.run([compiler,*flags,*options,'-o',command[-1]],check=True,env=env,cwd=build)
        subprocess.run(command,check=True,timeout=30,cwd=build)
    return hashes
