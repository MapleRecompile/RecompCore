"""Run the actual deferred and immediate object wait paths on both kernels."""
import re
import subprocess
from pathlib import Path

def compare_wait(build,env,legacy,generated):
    for name,source in [('reference',legacy),('candidate',generated)]:
        names=['handle_new','handle_any','handle_get','reuse_named_object','win32_close_handle',
               'k_CloseHandle','k_HeapDestroy','k_FindClose','create_event_named','create_mutex_named',
               'k_CreateEventA','k_CreateMutexA','timer_fire','object_available',
               'object_take','release_mutexes_of_locked','sched_satisfy_locked',
               'sched_wait_objects','sched_wake_all']
        if name=='candidate':
            names.insert(names.index('sched_satisfy_locked'),'core_wait_probe')
            names.append('core_signal_waiters')
        names+=['k_CreateSemaphoreA','k_ReleaseSemaphore','k_SetEvent','k_ResetEvent','k_ReleaseMutex']
        objects,=re.findall(r'^enum HKind \{.*?^\};\s+struct HObj \{.*?^\};',source,re.M|re.S)
        (build/'objects.inc').write_text(objects+'\n')
        bodies=[]
        for fn in names:
            matches=re.findall(r'^(?:auto |void |bool |uint32_t |HObj \*)'+fn+r'\([^;{}]*\) \{.*?^\}',source,re.M|re.S)
            if len(matches)!=1:
                raise ValueError(f'{name} scheduler function changed: {fn}')
            bodies.append(matches[0])
        (build/f'{name}.inc').write_text('\n'.join(bodies))
        flags=['-std=c++20','-UNDEBUG','-I',build,Path(__file__).with_suffix('.cpp')]
        if name=='candidate':
            flags.append('-DCANDIDATE')
        for compiler,options,command in [('c++',[],[build/'wait']),
                ('em++',['-sENVIRONMENT=node'],['node',build/'wait.js'])]:
            subprocess.run([compiler,*flags,*options,'-o',command[-1]],check=True,env=env,cwd=build)
            subprocess.run(command,check=True,timeout=30,cwd=build,env=env)
            print(name,compiler,'object waits passed',flush=True)
