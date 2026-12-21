"""Validate the two consumer inventories and join observed APIs to release evidence."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from io import StringIO
from pathlib import Path
import re

if __package__:
    from .call_differences import differences
    from .paired_coverage import paired
    from .maple_l2_evidence import matrix
else:
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from tools.call_differences import differences
    from tools.paired_coverage import paired
    from tools.maple_l2_evidence import matrix

DOCS=Path(__file__).resolve().parents[1]/'docs'
INVENTORY_SHA256='d0aa213205ba51482078169ff9d9a8a6458ccfb94198f98a631062d1e1246460'
PROJECTS={'ReBF2':('bf',1224,1066,434,4,29,0),'ReMaple':('maple',770,549,342,293,3,22)}
OPTIONAL={('ReMaple','kernel32.dll','Fls'+name) for name in ('Alloc','GetValue','SetValue','Free')}
SCENES={'audio-cold','audio-warm','fourth-job-cold','fourth-job-warm','chrome-offline'}


def counts(field):
    result={}
    if field:
        for item in field.split('|'):
            scene,_,value=item.rpartition('=')
            if not scene or scene in result or not value.isdecimal() or int(value)<1:
                raise ValueError(('invalid activity',item))
            result[scene]=int(value)
    return result


def gap(r):
    if 'fixed success only' in r['isolated_scope'].lower():
        return 'fixed success only'
    if re.search('untested|unverified',r['failure'],re.I):
        return r['failure']
    return ''


def backlog(ledger):
    out=StringIO()
    writer=csv.writer(out,lineterminator='\n')
    writer.writerow(['project','dll','api','gap','static','resolved','observed','evidence'])
    for row in csv.DictReader(StringIO(ledger)):
        missing=gap(row)
        if missing:
            writer.writerow([row['project'],row['dll'],row['api'],missing,
                             *(int(bool(row[k])) for k in ('owners','resolved','calls')),row['evidence']])
    return out.getvalue()


def inventory(rows):
    seen=set()
    modules=defaultdict(Counter)
    for r in rows:
        key=r['project'],r['dll'],r['api']
        if key in seen or key[0] not in PROJECTS or not all(key):
            raise ValueError(('unexpected interface',key))
        seen.add(key)
        static=bool(r['owners'])
        calls,resolved,absent=map(counts,(r['calls'],r['resolved'],r['absent']))
        module=modules[key[:2]]
        if key in OPTIONAL:
            if (static or calls or resolved or absent.keys()!=SCENES or
                    r['coverage']!='missing' or r['evidence']!='lookup-only'):
                raise ValueError(('unexpected XP probe',key))
            module['absent']+=1
            continue
        first=r['location_or_candidate'].partition('|')[0]
        if (absent or not (static or calls or resolved) or first in ('','unknown') or
                first.endswith('::nullptr') or r['coverage']!='partial' or
                not all(r[k].strip() for k in ('evidence','isolated_scope','declaration','failure','browser')) or
                not re.fullmatch(r'True|False|callback: .+',r['blocking']) or r['thread']!='guest'):
            raise ValueError(('incomplete binding or behavior',key))
        data='data export' in r['declaration']
        if data:
            if calls or r['convention'] or r['stack_words'] or r['returns']:
                raise ValueError(('callable data export',key))
        elif (not r['returns'] or not r['convention'] or
              not (r['stack_words'].isdecimal() or
                   r['convention']=='cdecl' and ('...' in r['declaration'] or r['declaration'].endswith('fixed prefix')))):
            raise ValueError(('missing ABI',key))
        module.update(required=1,static=int(static),ordinal=int(static and key[2].startswith('#')),
                      observed=int(bool(calls)),observed_only=int(bool(calls) and not static),
                      calls=sum(calls.values()),resolved=int(bool(resolved)),data=int(data),
                      null_shim=int('::nullptr' in r['location_or_candidate']))
        if gap(r):
            module['open_errors']+=1
            module['open_dynamic']+=bool(resolved)
            module['open_observed']+=bool(calls)
    if not OPTIONAL<=seen:
        raise ValueError('missing XP probes')
    return modules


def identity(rows):
    # Keep scene counts out of the fingerprint. Timers and polling vary across runs.
    records=[]
    for r in rows:
        record=[r[k] for k in ('project','dll','api','owners','convention','stack_words',
                               'argument_bits','returns','location_or_candidate')]
        records.append(record+[sorted(counts(r[k])) for k in ('calls','resolved','absent')])
    return hashlib.sha256(json.dumps(sorted(records),separators=(',',':')).encode()).hexdigest()


def check_failure_evidence(rows,linked,task):
    """Require actual cases for the final review, independent of the gap labels."""
    index={(r['project'],r['dll'],r['api']):r for r in rows}
    cases={}
    for name,count in [('allocator_paths',30),('vc7_boundaries',12),('crt_refusal',1)]:
        suite=linked[name]
        script=DOCS.parent/'tests'/(name+'.mjs')
        if (suite['wasm']!=linked['wasm'] or
                hashlib.sha256(script.read_bytes()).hexdigest()!=suite['fixture']):
            raise ValueError('stale failure evidence '+name)
        entries=suite['entries']
        targets=suite['checks'] if name=='vc7_boundaries' else entries
        if len(targets)!=count:
            raise ValueError('incomplete failure evidence '+name)
        for api in targets:
            entry=entries[api]
            dll=entry.get('lib','msvcr71.dll' if name=='crt_refusal' else 'msvcp71.dll')
            key=('ReBF2',dll,api)
            row=index[key]
            if (key in cases or script.name not in row['isolated_scope'] or
                    str(entry['words'])!=row['stack_words']):
                raise ValueError(('unlinked failure evidence',key))
            cases[key]=name
            if name=='allocator_paths':
                if (entry['rejected']<=0 or row['failure']!=entry['outcome'] or
                        entry['attempts']!=(2 if entry['outcome']=='exact capacity retry' else 1)):
                    raise ValueError(('invalid allocation refusal',key))
            elif name=='vc7_boundaries':
                if not entry['calls'] or targets[api]!=row['failure']:
                    raise ValueError(('invalid boundary case',key))
            elif entry['calls']!=2 or 'ENOMEM' not in row['isolated_scope']:
                raise ValueError('missing CRT refusal')
    unwind=linked['vc7_unwind']
    if (unwind['states']!=[0,1,1,0] or unwind['wasm']!=linked['wasm'] or
            unwind['fixture']!=hashlib.sha256((DOCS.parent/'tests/vc7_unwind.mjs').read_bytes()).hexdigest() or
            'vc7_unwind.mjs' not in index['ReBF2','msvcp71.dll',unwind['api']]['isolated_scope']):
        raise ValueError('missing guest unwind transitions')
    for api,n in [('ZtlTaskMemAllocImp',2),('ZtlTaskMemReallocImp',1)]:
        row=index['ReMaple','maplestory.exe',api]
        sample=task['results'][api]
        if (sample.get('access_violations')!=n or not sample['calls'] or not row['resolved'] or
                '0xc0000005' not in row['failure'] or 'maple_taskmem.cpp' not in row['evidence']):
            raise ValueError('missing guest SEH transfer '+api)


def report(files):
    def read(name):
        return list(csv.DictReader(StringIO(files[name])))
    rows=read('api-ledger')
    modules=inventory(rows)
    if identity(rows)!=INVENTORY_SHA256:
        raise ValueError('review changed L1 targets, bindings or ABI')
    base=DOCS/'baselines'
    check_failure_evidence(rows,json.loads((base/'bf-release-exports.json').read_text()),
                           json.loads((base/'maple-taskmem.json').read_text()))
    deltas=StringIO()
    differences([dict(r,calls=counts(r['calls'])) for r in rows],
                StringIO(files['bf-return-checks']),StringIO(files['maple-return-checks']),deltas)
    if files['call-differences']!=deltas.getvalue():
        raise ValueError('stale scene counts')
    pairs,controlled=StringIO(),StringIO()
    paired(files['api-ledger'],DOCS/'baselines',pairs)
    matrix(pairs.getvalue(),controlled)
    if pairs.getvalue()!=files['paired-coverage'] or controlled.getvalue()!=files['maple-l2']:
        raise ValueError('stale paired or controlled coverage')
    for r in read('paired-coverage'):
        m=modules[r['project'],r['dll']]
        m['paired']=int(r['paired'])
        m['controlled']=int(r['other_evidence_only'])
        if m['paired']+m['controlled']!=m['observed'] or (r['project']=='ReBF2' and m['controlled']):
            raise ValueError(('missing behavioral comparison',r['dll']))
    for project,(prefix,*expected) in PROJECTS.items():
        observed={(r['dll'],r['api']):(r['convention'],r['stack_words'])
                  for r in rows if r['project']==project and r['calls']}
        for r in read(prefix+'-return-checks'):
            key=r['dll'],r['api']
            if observed.pop(key,None)!=(r['convention'],r['stack_words']):
                raise ValueError(('return ABI mismatch',project,key))
            for k,value in r.items():
                if k.endswith(('_direct','_resumed','_wasm','_entered','_returned')) and not value.isdecimal():
                    raise ValueError(('invalid count',key,k))
                if k.endswith('_returned') and int(value)>int(r[k[:-9]+'_entered']):
                    raise ValueError(('extra returns',key,k))
        if observed:
            raise ValueError(('missing returns',project,next(iter(observed))))
        total=sum((c for (p,_),c in modules.items() if p==project),Counter())
        if [total[k] for k in ('required','static','observed','resolved','data','null_shim')]!=expected:
            raise ValueError(('review changed release inventory',project,total))
        modules[project,'TOTAL']=total
    pending=set(modules)
    out=StringIO()
    writer=csv.writer(out,lineterminator='\n')
    fields='required static resolved absent data observed paired controlled open_errors open_dynamic open_observed'.split()
    writer.writerow(['project','dll',*fields])
    for r in read('api-coverage'):
        key=r['project'],r['dll']
        if key not in pending:
            raise ValueError(('unexpected module',key))
        pending.remove(key)
        for field in 'static ordinal observed observed_only calls resolved absent null_shim abi_conflicts'.split():
            if int(r[field])!=modules[key][field]:
                raise ValueError(('inventory mismatch',key,field))
        writer.writerow([*key,*(modules[key][k] for k in fields)])
    if pending:
        raise ValueError(('missing modules',pending))
    return out.getvalue()


INPUTS=('api-ledger','api-coverage','paired-coverage','maple-l2','bf-return-checks','maple-return-checks','call-differences')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write',action='store_true',help='refresh the report without certifying L2')
    args=parser.parse_args()
    folder=DOCS/'plan'
    target=folder/'release-coverage.csv'
    files={k:(folder/(k+'.csv')).read_text() for k in INPUTS}
    result=report(files)
    for path,content in [(target,result),(folder/'release-open.csv',backlog(files['api-ledger']))]:
        if args.write:
            path.write_text(content)
        elif path.read_text()!=content:
            raise ValueError('stale release report '+path.name)
    totals=[r for r in csv.DictReader(StringIO(result)) if r['dll']=='TOTAL']
    for r in totals:
        print(r['project'],'L1',r['required'],'observed',r['observed'],'open error paths',r['open_errors'])
    if not args.write and any(int(r['open_errors']) for r in totals):
        raise SystemExit('L2 incomplete')
