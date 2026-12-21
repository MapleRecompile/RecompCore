"""Capture import counts for an isolated, validated ReBF2 offline round."""
import argparse
import json
from pathlib import Path
import re
import sys


def validate_route_checks(checks):
    if not isinstance(checks,dict) or checks.keys()!={'cold','warm'}:
        raise ValueError('missing route checks')
    for mode,item in checks.items():
        def natural(n):
            return type(n) is int and n>=0
        if (not isinstance(item,dict) or any(not natural(item.get(k)) or not item[k]
                for k in ('nonzero','plays','signalBuffers'))
                or not natural(item.get('audioErrors')) or item['audioErrors']!=0
                or item.get('modules')!=['attach','detach']):
            raise ValueError('invalid route audio or map lifecycle '+mode)
        for key,names in [('frames',['spawn','turn','move']),('draws',['selected','spawn','turn','move'])]:
            values=item.get(key)
            if (not isinstance(values,dict) or set(values)!=set(names)
                    or not all(natural(values[k]) for k in names)
                    or any(values[a]>=values[b] for a,b in zip(names,names[1:]))):
                raise ValueError('invalid route '+key+' '+mode)
        walk=item.get('walk')
        if (not isinstance(walk,list) or len(walk)!=2 or not all(map(natural,walk))
                or not item['frames']['turn']<=walk[0]<=walk[1]<=item['frames']['move']
                or walk[1]-walk[0]<30):
            raise ValueError('invalid route movement '+mode)


def validate_walk(sample,counts,route):
    from tools.input_evidence import checked_walk
    result=checked_walk(sample,counts)
    frames=[frame for frame,key,_ in result['edges'] if key=='KeyW']
    if frames!=route['walk']:
        raise ValueError('movement frames disagree with input trace')
    keyboard=sample['keyboard']
    if keyboard['queued']!=keyboard['read'] or keyboard['dropped']:
        raise ValueError('incomplete keyboard delivery')
    return [frame for frame,key,_ in result['reads'] if key=='KeyW']


def events(data):
    if 'routeChecks' in data:
        validate_route_checks(data['routeChecks'])
    if not re.fullmatch('[a-f0-9]{64}',data['wasm']):
        raise ValueError('invalid Wasm digest')
    if data['scene']!='return-menu' or set(data['calls'])!={'cold','warm'}:
        raise ValueError('expected both browser sessions')
    states='menu maps selection loading joined selected spawn turn move disconnect returned'.split()
    expected={mode+'/'+state for mode in data['calls'] for state in states}
    if set(data['frames'])!=expected or not all(re.fullmatch('[a-f0-9]{64}',h) for h in data['frames'].values()):
        raise ValueError('incomplete browser frame evidence')
    previews={'a2eac1935cacea844fd0eaf56425f655d044182502a5f636f65d7fb5e2452a97',
              '1189e032d0e4655ae6d3fee5619990e8b3313df975aa1eef4fca19ae449a8cb2'}
    joined='240adbaaac1147ccb4130c1a46a58c8359ac8569e6526c726fcbff8f623e6bec'
    for mode,counts in data['calls'].items():
        frames={state:data['frames'][mode+'/'+state] for state in states}
        if frames['selection'] not in previews or frames['loading']!=joined:
            raise ValueError('unexpected map preview or join screen')
        if len({frames[k] for k in ('spawn','turn','move')})!=3:
            raise ValueError('static gameplay')
        if not counts or not counts.get('USER32.dll!DispatchMessageA'):
            raise ValueError('missing menu calls')
        for name,count in counts.items():
            dll,api=name.split('!',1)
            if not dll or not api or type(count) is not int or count<=0:
                raise ValueError('invalid browser import')
            yield dict(project='ReBF2',dll=dll,api='#'+api if api.isdecimal() else api,
                       scene='oman-'+mode,count=count)


def round_differences(reference,candidate):
    """Keep absent calls distinct from frequency drift and matching scene hashes."""
    for report in (reference,candidate):
        list(events(report))
    if reference['wasm']!=candidate['wasm']:
        raise ValueError('different Oman binaries')
    changes={}
    for mode,before in reference['calls'].items():
        after=candidate['calls'][mode]
        changes[mode]=dict(
            missing=sorted(before.keys()-after.keys()),
            added=sorted(after.keys()-before.keys()),
            counts={k:after[k]-n for k,n in before.items() if k in after and after[k]!=n},
            matching_frames=sorted(k.split('/')[1] for k,v in reference['frames'].items()
                                   if k.startswith(mode+'/') and candidate['frames'][k]==v))
    return changes


def compare_rounds(reference,candidate):
    changes=round_differences(reference,candidate)
    if any(d['missing'] or d['added'] for d in changes.values()):
        raise ValueError(('Oman coverage changed',
                          {k:(d['missing'],d['added']) for k,d in changes.items()}))
    return {k:d['counts'] for k,d in changes.items()}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('output',type=Path)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--input',action='store_true',help='observe keyboard delivery in a disposable copy')
    mode.add_argument('--sync-input',action='store_true',help='also await DOM dispatch on scripted key frames')
    mode.add_argument('--two-frame-join',action='store_true',help='synchronized input with a two-frame join Escape in the private copy')
    args=parser.parse_args()
    if args.output.exists():
        parser.error('output already exists')
    bf=args.project.resolve()
    sys.path.insert(0,str(bf/'tools'))
    from core_scene import digest,run,ROUTES
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from recompcore.candidate import replay_frames
    web=bf/'build/web'
    build=digest(web/'bf2fx.wasm')
    calls={}
    sync=args.sync_input or args.two_frame_join
    observations={}
    def observe(mode,trace,keyboard):
        observations[mode]=dict(trace=trace,keyboard=keyboard)
    options=dict(observe_input=observe,sync_input=sync) if sync or args.input else {}
    if args.two_frame_join:options["join_frames"]=2
    rows=run(web,'return-menu',1,build,observe_calls=calls.update,**options)
    replay_frames(rows,'return-menu',1,build,'web/bf2fx.wasm',ROUTES['return-menu'])
    data=dict(scene='return-menu',wasm=build,calls=calls,
              frames={row['mode']+'/'+row['state']:row['hash'] for row in rows})
    data['routeChecks']={row['mode']:row['routeChecks'] for row in rows if row['state']=='returned'}
    if observations:
        data['input']=observations
        data['sync_input']=sync
        data['join_frames']=options.get('join_frames',1)
    print(len(list(events(data))),'observations')
    if digest(web/'bf2fx.wasm')!=build:
        raise ValueError('browser build changed')
    base=Path(__file__).resolve().parents[1]/'docs/baselines/bf-oman-api.json'
    changes=round_differences(json.loads(base.read_text()),data)
    for mode,delta in changes.items():
        print(mode,'missing',delta['missing'],'added',delta['added'],
              'frequency changes',len(delta['counts']),'matching frames',delta['matching_frames'])
    if options:
        if set(observations)!={'cold','warm'}:
            raise ValueError('missing keyboard capture')
        for mode,sample in observations.items():
            frames=validate_walk(sample,calls[mode],data['routeChecks'][mode])
            print(mode,'movement read frames',frames)
    with args.output.open('x') as out:
        json.dump(data,out,indent=2,sort_keys=True)
        out.write('\n')
