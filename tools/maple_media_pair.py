"""Compare isolated browser probes. Keep only field differences and trace hashes."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path

if __package__:
    from .maple_calls import ROUTES
    from .maple_stacks import GAME_PENDING, key, validate_slots
else:
    from maple_calls import ROUTES
    from maple_stacks import GAME_PENDING, key, validate_slots

ROOT=Path(__file__).resolve().parents[1]
FIELDS=('order','thread','stack','eax','error','bytes','memory')
MEDIA={'gdi32.dll','dsound.dll','winmm.dll'}


def signature(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


def compare_samples(a,b):
    changed=Counter()
    for x,y in zip(a,b):
        for name,v,w in zip(FIELDS,x,y,strict=True):
            if v!=w:changed[name]+=1
    if len(a)!=len(b):changed['length']=abs(len(a)-len(b))
    return dict(control=len(a),current=len(b),changes=dict(changed))


def validate(report,index,scene):
    slots=report['slots']
    called,checked=validate_slots(index,slots)
    if called-checked!=GAME_PENDING:raise ValueError(("different exceptional exits",called-checked))
    if (set(called)!=set(index) or sum(called.values())!=report['total']
            or set(report['samples'])!=set(slots)):
        raise ValueError('incomplete browser sample inventory')
    if set(report['frames'])!=set(ROUTES[scene].split()):
        raise ValueError('missing scene checkpoint')
    for name,(_,_,returns,pop) in slots.items():
        sample=report['samples'][name]
        if (not min(returns,4)<=len(sample)<=returns or
                any(len(r)!=7 or any(type(n) is not int or n<0 for n in r)
                    or not 1<=r[0]<=4 or r[2]!=pop for r in sample)):
            raise ValueError('invalid sampled return '+name)
        # Multiple trampoline slots may expose the same guest name.
        order=Counter(r[0] for r in sample)
        if any(order[i]<order[i+1] for i in range(1,4)):
            raise ValueError('missing earlier sample '+name)


def probe_inputs():
    paths=['maple_media.inc','maple_media.py','maple_files_browser.py','maple_stack.inc',
           'maple_stack.py','maple_browser.py','maple_config.py']
    return {p:hashlib.sha256((ROOT/'tests'/p).read_bytes()).hexdigest() for p in paths}


def pair(folder):
    with (ROOT/'docs/plan/api-ledger.csv').open() as f:
        rows=[r for r in csv.DictReader(f) if r['project']=='ReMaple']
    result={'builds':{},'scenes':{},'inputs':probe_inputs()}
    for scene in ROUTES:
        raw=[]
        for side in ('control','current'):
            data=json.loads((folder/(side+'-'+scene+'.json')).read_text())
            if (len(bytes.fromhex(data['wasm']))!=32 or
                    result['builds'].setdefault(side,data['wasm'])!=data['wasm']
                    or set(data['reports'])!={'cold','warm'}):
                raise ValueError('wrong scene build')
            raw.append(data['reports'])
        if len(set(result['builds'].values()))!=2:
            raise ValueError('missing control build')
        for mode in ('cold','warm'):
            route=scene+'-'+mode
            index={(r['dll'],r['api']):dict(convention=r['convention'],words=int(r['stack_words']) if r['stack_words'] else None)
                   for r in rows if any(x.startswith(route+'=') for x in r['calls'].split('|'))}
            a,b=[v[mode] for v in raw]
            for report in (a,b):validate(report,index,scene)
            if a['slots'].keys()!=b['slots'].keys():
                raise ValueError('changed scene import names')
            entries={}
            for name in a['slots']:
                left,right=a['slots'][name],b['slots'][name]
                if left[0]!=right[0] or left[3]!=right[3] or left[1]-left[2]!=right[1]-right[2]:
                    raise ValueError(('different return cleanup',route,name,left,right))
                row=compare_samples(a['samples'][name],b['samples'][name])
                entries[name]=[left[1],right[1],left[2],right[2],row['control'],row['current'],row['changes']]
            close,=[n for n in entries if key(n)==('advapi32.dll','RegCloseKey')]
            result['scenes'][route]=dict(control=signature(a),current=signature(b),
                close_status=[[s[3] for s in r['samples'][close]] for r in (a,b)],
                frames={s:a['frames'][s]==b['frames'][s] for s in a['frames']},entries=entries)
    return result


def summarize_pairs(result,out,inventory=None):
    """Validate published summaries and identify samples equal on all routes."""
    if result['inputs']!=probe_inputs():raise ValueError('changed browser probe')
    builds=result['builds']
    if (set(builds)!={'control','current'} or len(set(builds.values()))!=2
            or any(len(bytes.fromhex(v))!=32 for v in builds.values())):
        raise ValueError('incomplete media builds')
    if set(result['scenes'])!={s+'-'+m for s in ROUTES for m in ('cold','warm')}:
        raise ValueError('missing paired route')
    writer=csv.writer(out,lineterminator='\n')
    writer.writerow(['scene','dll','api','control_calls','current_calls','control_returns','current_returns',
                     'control_samples','current_samples','changed_fields'])
    same=Counter()
    different=set()
    for route,report in sorted(result['scenes'].items()):
        scene=route.rsplit('-',1)[0]
        if (not report['entries'] or set(report['frames'])!=set(ROUTES[scene].split())
                or not all(type(v) is bool for v in report['frames'].values())
                or any(len(bytes.fromhex(report[k]))!=32 for k in ('control','current'))):
            raise ValueError('incomplete paired scene '+route)
        if inventory is not None and {key(k) for k in report['entries']}!=inventory[route]:
            raise ValueError('changed scene inventory '+route)
        pending=Counter()
        for name,row in sorted(report['entries'].items()):
            ac,bc,ar,br,an,bn,changes=row
            if (any(type(n) is not int for n in row[:6]) or not 0<ac or not 0<bc or
                    not 0<=min(4,ar)<=an<=ar<=ac or not 0<=min(4,br)<=bn<=br<=bc
                    or ac-ar!=bc-br or changes.get('length',0)!=abs(an-bn)
                    or any(type(n) is not int or n<=0 or (field!='length' and
                           (field not in FIELDS or n>min(an,bn))) for field,n in changes.items())):
                raise ValueError(('invalid paired return',route,name))
            dll,api=key(name)
            pending[dll,api]+=ac-ar
            if changes or not an:
                different.add((dll,api))
            else:
                same[dll+'!'+api]+=an
            if changes or not an or ac!=bc:
                fields='|'.join(f'{k}={n}' for k,n in sorted(changes.items()))
                writer.writerow([route,dll,api,*row[:6],fields if an or bn else 'no-normal-return'])
        if +pending!=GAME_PENDING:
            raise ValueError('unreviewed pending scene returns')
    return {k:v for k,v in same.items() if key(k) not in different}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    result=pair(args.folder)
    path=ROOT/'docs/baselines/maple-media-pair.json'
    if args.write:
        path.write_text(json.dumps(result,sort_keys=True,separators=(',',':'))+'\n')
    elif result!=json.loads(path.read_text()):
        raise ValueError('changed media pair')
    for route,report in result['scenes'].items():
        rows=report['entries']
        media=[v for k,v in rows.items() if key(k)[0] in MEDIA]
        print(route,len(rows),sum(min(r[4:6]) for r in rows.values()),'samples',
              sum(not r[6] and bool(r[4]) for r in media),'of',len(media),'media interfaces matched')
