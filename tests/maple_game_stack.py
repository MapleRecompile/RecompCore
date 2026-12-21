"""Audit counted guest dispatch returns during both disposable world routes."""
import argparse
import json
import subprocess
from pathlib import Path
import sys
from maple_stack import run,root
from tools.maple_calls import ROUTES,summarize,digest,events
from tools.maple_stacks import fingerprints,paired_counts,summarize as offline
from recompcore.candidate import replay_frames


def capture_reference(project,folder,build,scenes,sha):
    if digest(build/'v083-startup.wasm')!=sha:
        raise ValueError('unexpected reference build')
    for scene in scenes:
        subprocess.run([sys.executable,'-B',root/'tools/maple_calls.py',project,build,scene,
                        folder/f'maple-{scene}-api.json'],check=True)


def capture(project,folder,scenes,paired=False):
    sys.path.insert(0,str(project/'tools/s6'))
    from core_scene import run as replay
    hashes=fingerprints(project)
    def save(name,data):
        if hashes!=fingerprints(project):
            raise ValueError('changed stack fixture')
        with (folder/name).open('x') as out:
            json.dump(data,out,sort_keys=True,indent=2)
            out.write('\n')

    def after(build,raw):
        reference=offline(raw)
        reference['sources']=hashes
        save('maple-stack.json',reference)
        if paired:
            from maple_browser import replay_worker
            guest=replay_worker(project,build/'api-control',build/'reference',raw['clock'],stack=True)
            probe=replay_worker(project,build/'api-probe',build,guest['clock'],stack=True)
            save('maple-offline-api.json',paired_counts(reference,raw,guest,probe))
            capture_reference(project,folder,build/'reference',scenes,reference['reference'])
        sha=reference['wasm']
        for scene in scenes:
            reports={}
            def collect(mode,lines):
                if mode in reports:
                    raise ValueError('duplicate replay')
                stacks=[line for line in lines if line.startswith('S11_STACK ')]
                report=summarize([line for line in lines if not line.startswith('S11_STACK ')])
                report['stacks']=stacks
                reports[mode]=report
                print(scene,mode,len(stacks),report['total'],[s for s in stacks
                      if s.split()[3]!=s.split()[4] or not s.endswith(' 0 0 0')][:20],flush=True)
            rows=replay(build,scene,0,sha,observe_calls=collect)
            replay_frames(rows,scene,0,sha,'v083-startup.wasm',ROUTES[scene].split())
            if digest(build/'v083-startup.wasm')!=sha:
                raise ValueError('changed replay binary')
            for mode,report in reports.items():
                report['frames']={r['state']:r['hash'] for r in rows if r['mode']==mode}
            data=dict(wasm=sha,scene=scene,reports=reports)
            list(events(data))
            save('maple-'+scene+'-stack.json',data)
    run(project,after)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('folder',type=Path)
    parser.add_argument('scenes',nargs='*')
    parser.add_argument('--paired',action='store_true',help='also capture APIs on the uninstrumented link')
    args=parser.parse_args()
    if set(args.scenes)-ROUTES.keys():
        parser.error('unknown route')
    capture(args.project.resolve(),args.folder.resolve(),args.scenes or ROUTES,args.paired)
