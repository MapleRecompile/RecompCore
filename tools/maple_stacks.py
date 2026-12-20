"""Validate per-trampoline offline evidence against registry widths and S8 totals."""
from collections import Counter
import hashlib
from pathlib import Path
import re


def fingerprints(project):
    files=[project/'tools/vendor/recomp-kit/runtime/imports.cpp',project/'runtime/import-policy.cpp']
    tests=Path(__file__).resolve().parents[1]/'tests'
    files.extend(tests/name for name in ['maple_stack.inc','maple_stack.py','maple_browser.py','maple_config.py'])
    return {file.name:hashlib.sha256(file.read_bytes()).hexdigest() for file in files}


def key(name):
    dll,api=name.split('!',1)
    if not dll or not api:
        raise ValueError(name)
    return dll.lower(),('#'+api[3:] if re.fullmatch(r'ord[0-9]+',api) else api)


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


def attach(rows,report):
    if (any(not re.fullmatch('[0-9a-f]{64}',report[k]) for k in ('reference','wasm'))
            or report['reference']==report['wasm']):
        raise ValueError('invalid offline build pair')
    index={(r['dll'],r['api']):r for r in rows if r['project']=='ReMaple' and r['calls'].get('chrome-offline')}
    checked=Counter()
    called=Counter()
    for name,values in report['slots'].items():
        ident=key(name)
        row=index.get(ident)
        if not row or len(values)!=4 or any(type(v) is not int or v<0 for v in values):
            raise ValueError(('invalid stack record',name))
        argc,hits,returns,pop=values
        cc=row['convention']
        words=255 if cc=='cdecl' else row['words']
        if (not hits or returns>hits or cc not in ('cdecl','stdcall','thiscall')
                or argc!=words or (argc>=254 and cc!='cdecl')
                or pop!=((4 if cc=='cdecl' else 4+4*argc) if returns else 0)):
            raise ValueError(('cleanup mismatch',name,values,cc,words))
        called[ident]+=hits
        checked[ident]+=returns
    if called!={k:r['calls']['chrome-offline'] for k,r in index.items()}:
        raise ValueError('different offline API totals')
    pending=called-checked
    reviewed={('kernel32.dll','WaitForSingleObject'):2,('kernel32.dll','WaitForMultipleObjects'):2,
              ('kernel32.dll','ExitProcess'):1,('kernel32.dll','RaiseException'):1,
              ('msvcr80.dll','__CxxFrameHandler3'):1}
    expected={k:n for k,n in reviewed.items() if k in called}
    if pending!=expected:
        raise ValueError(('unreviewed non-returning imports',pending))
    for ident,n in checked.items():
        if n:
            index[ident]['checked']=n
