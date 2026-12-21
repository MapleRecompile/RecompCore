"""Capture per-route import evidence from an isolated ReMaple browser replay."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

ROUTES={'audio':'login field inventory closed west east',
        'fourth-job':'login field ArrowRight ArrowLeft maple-warrior'}
KEY=r'[^!\s]+![^\s]+'

def check_xp_tls(rows,config):
    """Keep optional probes visible. Require evidence of the TLS path separately."""
    for name,expected in [('MAJOR',5),('MINOR',1),('BUILD',2600),('PLATFORM',2)]:
        if re.findall(r'^#define RECOMP_WINDOWS_'+name+r' (\d+)u$',config,re.M)!=[str(expected)]:
            raise ValueError('unreviewed guest OS profile')
    kernel={}
    for row in rows:
        if row['project']!='ReMaple' or row['dll']!='kernel32.dll':continue
        if row['api'] in kernel:raise ValueError('duplicate XP kernel entry '+row['api'])
        kernel[row['api']]=row
    scenes={'chrome-offline',*(route+'-'+mode for route in ROUTES for mode in ('cold','warm'))}
    for op in ('Alloc','Free','GetValue','SetValue'):
        probe=kernel.get('Fls'+op)
        if (not probe or probe['calls'] or probe['resolved'] or probe['owners']
                or set(probe['absent'])!=scenes
                or any(type(n) is not int or n<=0 for n in probe['absent'].values())):
            raise ValueError('changed XP FLS lookup: '+op)
        probe['scope']='XP 5.1 build 2600. Unresolved dynamic probe only. TLS allocation, reads and writes observed separately.'
        if op!='Free':
            calls=kernel.get('Tls'+op,{}).get('calls',{})
            if any(type(calls.get(scene)) is not int or calls[scene]<=0 for scene in scenes):
                raise ValueError('missing TLS calls: '+op)


def summarize(lines):
    calls,found,absent=Counter(),Counter(),Counter()
    totals=[]
    for line in lines:
        if m:=re.fullmatch(r'S8_API ('+KEY+r') ([1-9]\d*)',line):
            calls[m[1]]+=int(m[2])
        elif m:=re.fullmatch(r'S11_RESOLVE ('+KEY+r') ([01])',line):
            (found if m[2]=='1' else absent)[m[1]]+=1
        elif m:=re.fullmatch(r'S8_BOUNDARY imports=(\d+) denied_snapshot=\d+ unavailable_netbios=\d+',line):
            totals.append(int(m[1]))
        else:
            raise ValueError('invalid import record')
    if not calls or not found or totals!=[sum(calls.values())]:
        raise ValueError(('incomplete ReMaple import evidence',len(calls),len(found),totals,sum(calls.values())))
    return dict(calls=dict(calls),resolved=dict(found),absent=dict(absent),total=totals[0])


def events(data):
    scene=data['scene']
    if (scene not in ROUTES or set(data['reports'])!={'cold','warm'}
            or not re.fullmatch('[0-9a-f]{64}',data['wasm'])):
        raise ValueError('invalid ReMaple route')
    for mode,report in data['reports'].items():
        frames=report['frames']
        if (set(frames)!=set(ROUTES[scene].split()) or
                any(not re.fullmatch('[0-9a-f]{64}',h) for h in frames.values())):
            raise ValueError('missing ReMaple frame evidence')
        if len(set(frames.values()))==1:
            raise ValueError('static ReMaple route')
        if (not report['calls'] or not report['resolved'] or type(report['total']) is not int
                or sum(report['calls'].values())!=report['total']):
            raise ValueError('incomplete ReMaple counters')
        for group in ('calls','resolved','absent'):
            for key,count in report[group].items():
                if not re.fullmatch(KEY,key) or type(count) is not int or count<=0:
                    raise ValueError('invalid ReMaple interface')
                dll,api=key.split('!',1)
                if api.isdecimal():
                    api='#'+api
                elif re.fullmatch('ord[0-9]+',api):
                    api='#'+api[3:]
                event=dict(project='ReMaple',dll=dll,api=api,count=count,scene=scene+'-'+mode)
                if group!='calls':
                    event['found']=group=='resolved'
                yield event


def replay_evidence(folder):
    reports=[]
    for scene in ROUTES:
        data=json.loads((folder/f'maple-{scene}-api.json').read_text())
        if data['scene']!=scene or reports and reports[0]['wasm']!=data['wasm']:
            raise ValueError('inconsistent ReMaple route builds')
        reports.append(data)
    for data in reports:
        yield from events(data)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('build',type=Path)
    parser.add_argument('scene',choices=ROUTES)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    sys.path.insert(0,str(args.project.resolve()/'tools/s6'))
    from core_scene import run
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from recompcore.candidate import replay_frames
    build=args.build.resolve()
    wasm=build/'v083-startup.wasm'
    sha=digest(wasm)
    reports={}
    def capture(mode,lines):
        if mode in reports:
            raise ValueError('duplicate import evidence')
        reports[mode]=summarize(lines)
        print(mode,len(reports[mode]['calls']),'interfaces',flush=True)
    rows=run(build,args.scene,0,sha,observe_calls=capture)
    replay_frames(rows,args.scene,0,sha,'v083-startup.wasm',ROUTES[args.scene].split())
    if sha!=digest(wasm) or set(reports)!={'cold','warm'}:
        raise ValueError('stale or incomplete replay')
    for mode,report in reports.items():
        checks=[row for row in rows if row['mode']==mode]
        report['frames']={row['state']:row['hash'] for row in checks}
    data=dict(wasm=sha,scene=args.scene,reports=reports)
    list(events(data))
    with args.output.open('x') as out:
        json.dump(data,out,sort_keys=True,indent=2)
        out.write('\n')
