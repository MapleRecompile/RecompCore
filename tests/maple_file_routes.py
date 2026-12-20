"""Replay both read-only file configurations with disposable offline worlds."""
from pathlib import Path
import argparse
import json
import sys
import tempfile
from maple_browser import digest,profile_compare


def compare(project,output):
    sys.path[:0]=[str(project/'tools/s6'),str(Path(__file__).resolve().parents[1])]
    from core_scene import run,ROUTES
    from recompcore.candidate import replay_frames
    with tempfile.TemporaryDirectory(prefix='core-file-scenes-') as private:
        build=Path(private)
        profile_compare(project,build,False,replay_clock=True,readonly_files=True)
        evidence={}
        for variant,folder in [('control',build/'reference'),('current',build)]:
            sha=digest(folder/'v083-startup.wasm')
            evidence[variant]=dict(wasm=sha)
            for scene in ('audio','fourth-job'):
                rows=run(folder,scene,0,sha)
                frames=replay_frames(rows,scene,0,sha,'v083-startup.wasm',ROUTES[scene])
                if digest(folder/'v083-startup.wasm')!=sha:
                    raise ValueError('candidate changed during replay')
                evidence[variant][scene]=frames
                print(variant,scene,len(frames),'checkpoints',flush=True)
        if evidence['control']['wasm']==evidence['current']['wasm']:
            raise ValueError('missing control variant')
        with output.open('x') as f:
            json.dump(evidence,f,indent=2,sort_keys=True)
            f.write('\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    if args.output.exists():
        parser.error('output exists')
    compare(args.project.resolve(),args.output.resolve())
