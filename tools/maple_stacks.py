"""Validate per-trampoline offline evidence against registry widths and S8 totals."""
from collections import Counter
import hashlib
from pathlib import Path
import re


def fingerprints(project):
    files=[project/'tools/vendor/recomp-kit/runtime/imports.cpp',project/'runtime/import-policy.cpp']
    tests=Path(__file__).resolve().parents[1]/'tests'
    files.extend(project/'runtime'/name for name in ('file-kernel.inc','registry-enumeration.hpp','heap-index.cmake','scheduler.cmake','thread-handles.cmake','CMakeLists.txt','legacy_frame.hpp','legacy-msvc-eh.hpp',
                                                    'guest_filters.hpp','clipboard.cpp','legacy-stdio.cmake','legacy-cpp.cmake',
                                                    'startup.cpp','guest_input.inc','mouse-wait.cmake','guest_kernel.hpp','guest_windows.hpp','guest_beep.hpp','guest_crt.hpp','guest_seh3.hpp'))
    files.extend(project/'runtime/resources'/name for name in ('automation.hpp','automation.cmake','error-info.inc'))
    files.extend(project/'backends/audio'/name for name in ('miles.cpp','wave-mixer.inc','wave-device.cmake'))
    files.extend(project/'tools/vendor/recomp-kit/runtime'/name for name in ('misc.cpp','oleaut32.cpp','msvc_eh.cpp','crt_cpp.cpp'))
    files.extend(tests.parent/'runtime'/name for name in ('heap-region.inc','heap-owner.cmake','heap-kernel.cmake','tls.cmake','virtual-memory.cmake','virtual-memory.inc'))
    files.extend(tests/name for name in ['maple_stack.inc','maple_stack.py','maple_browser.py','maple_config.py'])
    return {file.name:hashlib.sha256(file.read_bytes()).hexdigest() for file in files}


def key(name):
    dll,api=name.split('!',1)
    if not dll or not api:
        raise ValueError(name)
    if api.isdecimal():
        api='#'+api
    elif re.fullmatch(r'ord[0-9]+',api):
        api='#'+api[3:]
    return dll.lower(),api


def summarize(data):
    counts=Counter()
    for line in data['counts']:
        if line.startswith('S8_API '):
            _,name,n=line.split()
            counts[name]+=int(n)
    actual=Counter()
    entries={}
    for line in data['stacks']:
        marker,name,*fields=line.split()
        if marker!='S11_STACK' or len(fields)!=7 or not all(re.fullmatch(r'[0-9]+',s) for s in fields):
            raise ValueError(line)
        argc,entered,returned,pop,bad_stack,bad_regs,bad_thread=map(int,fields)
        if (not entered or returned>entered or bad_stack or bad_regs or bad_thread
                or (argc>=254 and argc!=255)
                or pop!=((4 if argc==255 else 4+4*argc) if returned else 0)):
            raise ValueError(line)
        if name in entries and entries[name][0]!=argc:
            raise ValueError('conflicting slot widths '+name)
        actual[name]+=entered
        slot=entries.setdefault(name,[argc,0,0,0])
        slot[1]+=entered
        slot[2]+=returned
        if returned:
            slot[3]=pop
    if not counts or counts!=actual:
        raise ValueError(('incomplete stack report',counts-actual,actual-counts))
    return dict(reference=data['reference'],wasm=data['wasm'],slots=entries)


def paired_counts(reference,raw,guest,probe):
    from tools.maple_calls import summarize as check_counts
    if (guest['sha']!=reference['reference'] or probe['sha']!=reference['wasm']
            or Counter(guest['counts'])!=Counter(raw['counts'])
            or guest['milestones']!=probe['milestones']
            or any(Counter(probe[k])!=Counter(guest[k]) for k in ('counts','lookups'))
            or summarize(dict(probe,reference=guest['sha'],wasm=probe['sha']))['slots']!=reference['slots']):
        raise ValueError('changed paired offline replay')
    lines=guest['counts']+guest['lookups']
    check_counts(lines)
    return Counter(lines)


def attach(rows,report):
    if (any(not re.fullmatch('[0-9a-f]{64}',report[k]) for k in ('reference','wasm'))
            or report['reference']==report['wasm']):
        raise ValueError('invalid offline build pair')
    index={(r['dll'],r['api']):r for r in rows if r['project']=='ReMaple' and r['calls'].get('chrome-offline')}
    called,checked=validate_slots(index,report['slots'])
    if called!={k:r['calls']['chrome-offline'] for k,r in index.items()}:
        raise ValueError('different offline API totals')
    reviewed={('kernel32.dll','WaitForSingleObject'):2,('kernel32.dll','WaitForMultipleObjects'):2,
              ('kernel32.dll','ExitProcess'):1,('kernel32.dll','RaiseException'):1,
              ('msvcr80.dll','__CxxFrameHandler3'):1}
    expected={k:n for k,n in reviewed.items() if k in called}
    if called-checked!=expected:
        raise ValueError(('unreviewed non-returning imports',called-checked))
    for ident,n in checked.items():
        if n:
            index[ident]['checked']=n


def validate_slots(index,slots):
    checked=Counter()
    called=Counter()
    for name,values in slots.items():
        ident=key(name)
        row=index.get(ident)
        if not row or len(values)!=4 or any(type(v) is not int or v<0 for v in values):
            raise ValueError(('invalid stack record',name))
        argc,hits,returns,pop=values
        cc=row['convention']
        caller_cleanup=cc in ('cdecl','x87')
        words=255 if caller_cleanup else row['words']
        if (not hits or returns>hits or cc not in ('cdecl','stdcall','thiscall','x87')
                or argc!=words or (argc>=254 and not caller_cleanup) or (cc=='x87' and row['words']!=0)
                or pop!=((4 if caller_cleanup else 4+4*argc) if returns else 0)):
            raise ValueError(('cleanup mismatch',name,values,cc,words))
        called[ident]+=hits
        checked[ident]+=returns
    return called,checked


GAME_PENDING={
    ('kernel32.dll','WaitForSingleObject'):2,('kernel32.dll','WaitForMultipleObjects'):2,
    ('kernel32.dll','ExitProcess'):1,('kernel32.dll','ExitThread'):2,
    ('kernel32.dll','RaiseException'):2,('msvcr80.dll','__CxxFrameHandler3'):2,
    ('msvcr80.dll','__recomp_crt_thread'):1,
}


def check_tls_calls(before,after):
    """The fixed audio and fourth-job routes poll a TLS slot inside a saved-error pair."""
    changes={}
    for api in ('TlsAlloc','TlsSetValue','TlsGetValue','GetLastError','SetLastError'):
        name='kernel32.dll!'+api
        if name not in before or name not in after:
            raise ValueError('missing route TLS call '+api)
        changes[api]=after[name]-before[name]
    if (changes['TlsAlloc'] or changes['TlsSetValue'] or
            not changes['TlsGetValue']==changes['GetLastError']==changes['SetLastError']):
        raise ValueError(('unreviewed TLS call drift',changes))


def game_returns(index,baseline,data,offline):
    from tools.maple_calls import events
    if (baseline['wasm']!=offline['reference'] or data['wasm']!=offline['wasm']
            or data['scene']!=baseline['scene']):
        raise ValueError('different stack build or scene')
    list(events(baseline))
    list(events(data))
    result={}
    for mode,report in data['reports'].items():
        reference=baseline['reports'][mode]
        for field in ('calls','resolved','absent'):
            if report[field].keys()!=reference[field].keys():
                raise ValueError('changed game import inventory '+field)
        # Polling and rendering can change call counts. The paired builds
        # must still perform the same successful and failed dynamic lookups.
        for field in ('resolved','absent'):
            for name,count in reference[field].items():
                if report[field][name]!=count:
                    raise ValueError(f"changed lookup count {data['scene']} {mode} {field} {name}")
        check_tls_calls(reference['calls'],report['calls'])
        audit=summarize(dict(reference=offline['reference'],wasm=data['wasm'],
                       stacks=report['stacks'],counts=[f'S8_API {k} {v}' for k,v in report['calls'].items()]))
        called,checked=validate_slots(index,audit['slots'])
        if called-checked!=GAME_PENDING:
            raise ValueError(('unreviewed game stack exits',called-checked))
        result[mode]=called,checked
    return result


def return_matrix(rows,folder,offline,out):
    import csv
    import json
    from tools.maple_calls import ROUTES
    index={(r['dll'],r['api']):r for r in rows if r['project']=='ReMaple' and r['calls']}
    sessions={'chrome-offline':validate_slots(index,offline['slots'])}
    for scene in ROUTES:
        baseline=json.loads((folder/f'maple-{scene}-api.json').read_text())
        data=json.loads((folder/f'maple-{scene}-stack.json').read_text())
        if scene!=baseline['scene']:
            raise ValueError('swapped route baseline')
        reports=game_returns(index,baseline,data,offline)
        for mode in ('cold','warm'):
            sessions[scene+'-'+mode]=reports[mode]
    if set().union(*(calls.keys() for calls,_ in sessions.values()))!=index.keys():
        raise ValueError('missing stack sessions')
    writer=csv.writer(out,lineterminator='\n')
    writer.writerow(['dll','api','convention','stack_words']+
                    [label+'_'+field for label in sessions for field in ('entered','returned')])
    for ident,row in sorted(index.items()):
        writer.writerow([*ident,row['convention'],row['words']]+
                        [counts[ident] for pair in sessions.values() for counts in pair])


def attach_file_replay(rows,report):
    """Tie the paired file and registry run to the independently counted launch."""
    if (set(report)!={'calls','reference','wasm','trace','bytes','stat_inputs'}
            or not all(re.fullmatch('[0-9a-f]{64}',report[k]) for k in ('reference','wasm','trace'))
            or report['reference']==report['wasm'] or type(report['bytes']) is not int or report['bytes']<=0):
        raise ValueError('invalid offline file pair')
    required={
        'advapi32.dll':'RegCloseKey RegCreateKeyExA RegSetValueExA RegQueryValueExA',
        'msvcrt.dll':'memcpy memset',
        'winmm.dll':'timeGetTime',
        'kernel32.dll':('GetModuleFileNameA GetModuleFileNameW GetSystemTimeAsFileTime QueryPerformanceCounter '
                        'QueryPerformanceFrequency DeleteFileA FindFirstFileA FindNextFileA GetCurrentDirectoryA '
                        'GetFileType GetLocalTime GetSystemDirectoryA GetTempPathA GetWindowsDirectoryA '
                        'MultiByteToWideChar SystemTimeToFileTime WideCharToMultiByte')}
    expected={(dll,api) for dll,names in required.items() for api in names.split()}
    expected.update((r['dll'],r['api']) for r in rows if r['project']=='ReMaple'
                    and r['dll'] in ('user32.dll','ws2_32.dll') and r['calls'].get('chrome-offline'))
    counts={key(name):n for name,n in report['calls'].items()}
    if (len(counts)!=len(report['calls']) or not expected<=counts.keys()
            or any(type(n) is not int or n<=0 for n in counts.values())):
        raise ValueError('incomplete offline file trace')
    stats=report['stat_inputs']
    if (set(stats)!={'stat_atime','stat_mtime','stat_ctime'} or len(set(stats.values()))!=1
            or any(type(n) is not int or n<=0 for n in stats.values())):
        raise ValueError('incomplete stat replay')
    for row in rows:
        ident=row['dll'],row['api']
        if row['project']!='ReMaple' or ident not in counts:
            continue
        n=counts.pop(ident)
        if row['calls'].get('chrome-offline')!=n:
            raise ValueError(('different offline import count',ident,n))
        row['scope']=(row.get('scope','')+f' Paired offline replay with file/registry switches: {n} returns with replayed clocks and stat metadata.').strip()
    if counts:
        raise ValueError(('unknown file replay slots',sorted(counts)))
