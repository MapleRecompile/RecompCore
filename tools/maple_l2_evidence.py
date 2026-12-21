"""Preserve world differences and check controlled contracts separately."""
import argparse
import csv
from io import StringIO
import json
from pathlib import Path
import re

if __package__:
    from .maple_l2 import BASE, SUITES, digest
    from .maple_stacks import GAME_PENDING, key, validate_slots
    from .maple_calls import ROUTES
else:
    from maple_l2 import BASE, SUITES, digest
    from maple_stacks import GAME_PENDING, key, validate_slots
    from maple_calls import ROUTES

ROOT=BASE.parents[1]
TRANSFER={'ExitProcess','ExitThread','__CxxFrameHandler3','__recomp_crt_thread'}
EXPECTED={
    'CreateDIBSection':('gdi',3),'GetObjectA':('gdi',6),
    'IDirectSoundBuffer::GetCurrentPosition':('sound',6),
    'ImmNotifyIME':('input',4),'MsgWaitForMultipleObjects':('input',8),
    'EncodePointer':('system',5),'GetTickCount':('system',81),
    'Sleep':('system',6),'WaitForSingleObject':('system',1),
    'lstrcpyA':('hot',5),'recv':('network',5),'GetKeyState':('contracts',513),
    'ExitProcess':('io',1),'ExitThread':('io',2),'__recomp_crt_thread':('io',2),
    '__CxxFrameHandler3':('ui',3)
}
ROUNDS={s+'-'+m for s in ROUTES for m in ('cold','warm')}


def inputs():
    names=['maple_l2_world.inc','maple_l2_world.py','maple_media.py','maple_files_browser.py',
           'maple_stack.inc','maple_stack.py','maple_browser.py','maple_config.py']
    return {p:digest((ROOT/'tests'/p).read_text()) for p in names}


def read(name):
    return json.loads((BASE/(name+'.json')).read_text())


def collect(folder):
    with (ROOT/'docs/plan/api-ledger.csv').open() as f:
        rows=[r for r in csv.DictReader(f) if r['project']=='ReMaple']
    results={'inputs':inputs(),'builds':{},'scenes':{}}
    for side in ('control','current'):
        for scene,frames in ROUTES.items():
            raw=json.loads((folder/(side+'-'+scene+'.json')).read_text())
            if (results['builds'].setdefault(side,raw['wasm'])!=raw['wasm']
                    or set(raw['reports'])!={'cold','warm'}):
                raise ValueError('inconsistent world build')
            for mode,report in raw['reports'].items():
                route=scene+'-'+mode
                index={(r['dll'],r['api']):dict(convention=r['convention'],words=int(r['stack_words']) if r['stack_words'] else None)
                       for r in rows if any(x.startswith(route+'=') for x in r['calls'].split('|'))}
                called,returned=validate_slots(index,report['slots'])
                if (set(called)!=set(index) or sum(called.values())!=report['total'] or
                        called-returned!=GAME_PENDING or set(report['frames'])!=set(frames.split()) or
                        any(not re.fullmatch('[0-9a-f]{64}',v) for v in report['frames'].values())):
                    raise ValueError('world stack or checkpoints '+route)
                for api,values in report['observations'].items():
                    ident,=[i for i in called if i[1]==api]
                    if values[:2]!=[called[ident],returned[ident]]:
                        raise ValueError('different observed count '+api)
                results['scenes'].setdefault(route,{})[side]=dict(trace=digest(report),apis=report['observations'])
    return results


def validate(world,controlled,contracts):
    if controlled['contracts']!={s:digest(contracts[s]) for s in (*SUITES,'wait')}:
        raise ValueError('different Maple contract')
    if (set(controlled['probes'])!=set(SUITES) or set(controlled['interfaces'])!=set(EXPECTED)
            or any(not re.fullmatch('[0-9a-f]{64}',v) for v in controlled['probes'].values())):
        raise ValueError('incomplete controlled results')
    for api,(suite,count) in EXPECTED.items():
        item=controlled['interfaces'][api]
        if (item['suite']!=suite or type(item['cases']) is not int or item['cases']!=count
                or item['kind']!=('transfer' if api in TRANSFER else 'controlled')
                or not re.fullmatch('[0-9a-f]{64}',item['trace'])):
            raise ValueError('changed observation '+api)
    builds=world['builds']
    if (world['inputs']!=inputs() or set(builds)!={'control','current'}
            or len(set(builds.values()))!=2 or set(world['scenes'])!=ROUNDS
            or any(not re.fullmatch('[0-9a-f]{64}',v) for v in builds.values())):
        raise ValueError('different browser inputs')
    for route,sides in world['scenes'].items():
        if sides.keys()!=builds.keys():raise ValueError('missing variant '+route)
        for run in sides.values():
            if (run['apis'].keys()!=EXPECTED.keys()|{'RegCloseKey'}
                    or not re.fullmatch('[0-9a-f]{64}',run['trace'])):
                raise ValueError('missing API trace')
            for api,values in run['apis'].items():
                entered,returned,checked,bad,unknown,errors,zero,layout=values
                pending=sum(n for (_,name),n in GAME_PENDING.items() if name==api)
                if (any(type(n) is not int or n<0 for n in values) or not entered
                        or bad or (unknown and api!='EncodePointer')
                        or (api=='EncodePointer' and (not checked or not unknown))
                        or (api=='IDirectSoundBuffer::GetCurrentPosition' and not 0<layout<=checked)
                        or entered-returned!=pending or checked+bad+unknown!=returned
                        or errors>returned or zero>returned or (api!='RegCloseKey' and zero)
                        or (api in TRANSFER)!=(returned==0)):
                    raise ValueError(('invalid return path',route,api,values))
        for api in ('GetObjectA','CreateDIBSection'):
            if sides['control']['apis'][api][7]!=sides['current']['apis'][api][7]:
                raise ValueError(('different bitmap layout',route,api))


def matrix(pair_csv,out):
    world=read('maple-l2-world')
    controlled=read('maple-l2')
    validate(world,controlled,read('maple-contracts'))
    gaps={api:r['dll'] for r in csv.DictReader(StringIO(pair_csv)) if r['project']=='ReMaple'
          for api in r['other_apis'].split('|') if api}
    if gaps.keys()!=EXPECTED.keys():raise ValueError('reconcile world and controlled coverage')
    writer=csv.writer(out,lineterminator='\n')
    writer.writerow(['dll','api','suite','controlled_cases','kind','variant','entered','returned',
                     'verified','invalid','unclassified','last_error_changes','layout_differences'])
    for api,(suite,n) in sorted(EXPECTED.items()):
        scenes=list(world['scenes'].values())
        layouts=sum(r['control']['apis'][api][7]!=r['current']['apis'][api][7] for r in scenes) if suite=='gdi' else ''
        for side in ('control','current'):
            totals=[sum(field) for field in zip(*(r[side]['apis'][api] for r in scenes))]
            writer.writerow([gaps[api],api,suite,n,controlled['interfaces'][api]['kind'],side,*totals[:6],layouts])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    world=collect(args.folder)
    validate(world,read('maple-l2'),read('maple-contracts'))
    if args.write:
        (BASE/'maple-l2-world.json').write_text(json.dumps(world,sort_keys=True,indent=2)+'\n')
    elif world!=read('maple-l2-world'):
        raise ValueError('different world results')
