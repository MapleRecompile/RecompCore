"""Verify an isolated linked candidate before installing a standalone release."""
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile
from .release import digest
from .diagnostics import MISSING, transfer_kind


def snapshot(folder):
    files={}
    for path in sorted(folder.rglob('*')):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError('invalid candidate member')
        if path.is_file():
            files[path.relative_to(folder).as_posix()]=digest(path)
    return files


def check_replay(rows, scene, seed, last_step, build):
    if not isinstance(rows,list) or not rows or len(rows)%2:
        raise ValueError('incomplete browser results')
    length=len(rows)//2
    if length<=last_step:
        raise ValueError('failed step not reached')
    for i,row in enumerate(rows):
        mode='cold' if i<length else 'warm'
        if (not isinstance(row,dict) or row.get('scene')!=scene or row.get('mode')!=mode or row.get('build')!=build
                or type(row.get('index')) is not int or row['index']!=i%length
                or type(row.get('seed')) is not int or row['seed']!=seed
                or row.get('passed') is not True or row.get('browser') is not True):
            raise ValueError('invalid browser results')
    return length


def _routes(candidate,scenes,wasm,*,publishing=False):
    """Validate the consumer's ordered checkpoint contract, bound to candidate.json."""
    if 'routes' not in candidate:
        # Older bundles can still be rolled back. New game releases must
        # specify what both sessions need to reach before publication.
        if publishing and wasm in ('web/bf2fx.wasm','v083-startup.wasm'):
            raise ValueError('missing project routes')
        return {}
    routes=candidate['routes']
    if (not isinstance(routes,dict) or set(routes)!=set(scenes)
            or any(not isinstance(states,list) or not states or
                   any(not isinstance(s,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,96}',s)
                       for s in states) for states in routes.values())):
        raise ValueError('invalid project routes')
    fault=candidate['observation']
    if fault['scenario'] not in routes or fault['step']>=len(routes[fault['scenario']]):
        raise ValueError('fault outside project routes')
    return routes


def _frames(rows,length,wasm,scene,expected=None):
    """Keep only ordered frame digests and measured audio flags, never browser logs."""
    if not isinstance(rows,list) or len(rows)!=2*length:
        raise ValueError('incomplete replay evidence')
    frames=[]
    for i,row in enumerate(rows):
        if (not isinstance(row,dict) or not isinstance(row.get('state'),str)
                or not re.fullmatch(r'[A-Za-z0-9_.-]{1,96}',row['state'])
                or not isinstance(row.get('hash'),str) or not re.fullmatch('[a-f0-9]{64}',row['hash'])
                or i>=length and row['state']!=frames[i-length]['state']):
            raise ValueError('invalid scene frame')
        frame=dict(state=row['state'],hash=row['hash'])
        for field in ('sound','routeAudio'):
            if field in row:
                if type(row[field]) is not bool:
                    raise ValueError('invalid audio flag')
                frame[field]=row[field]
        frames.append(frame)
    if expected is not None and [r['state'] for r in frames]!=expected*2:
        raise ValueError('unexpected project checkpoints')
    for run in (frames[:length],frames[length:]):
        if wasm=='web/bf2fx.wasm' and scene in ('battle','return-menu') and not run[-1].get('routeAudio'):
            raise ValueError('missing route audio')
        if wasm=='v083-startup.wasm' and scene=='audio' and sum(r.get('sound',False) for r in run)<2:
            raise ValueError('missing field audio')
    return frames


def replay_frames(rows, scene, seed, build, wasm, expected, *, last_step=0):
    """Validate ordered evidence before publishing or reducing rows to per-state maps."""
    length=check_replay(rows,scene,seed,last_step,build)
    return _frames(rows,length,wasm,scene,expected)


def active_candidate(root, original, wasm):
    """Resolve a verified repair chain without confusing it with the unpatched build."""
    original=Path(original).resolve(strict=True)
    if root is None:
        return original,[]
    root=Path(root).resolve()
    current=root/'current'
    if not current.is_symlink():
        if current.exists():
            raise ValueError('current must be a release link')
        return original,[]
    prior=current.resolve(strict=True)
    if prior.parent!=root or not prior.is_dir():
        raise ValueError('invalid current release')
    return _bundle(prior,original,wasm)


def _bundle(prior,original,wasm):
    base=prior/wasm
    if base==original and not (prior/'verified.json').exists():
        return original,[]
    files=snapshot(prior)
    if not {'verified.json','candidate.json',wasm}<=files.keys():
        raise ValueError('incomplete current release')
    files.pop('verified.json')
    record=json.loads((prior/'verified.json').read_text())
    candidate=json.loads((prior/'candidate.json').read_text())
    entries=record['entries']
    scenes=record.get('scenes')
    if (not isinstance(scenes,dict) or not scenes
            or any(type(n) is not int or n<1 for n in scenes.values())
            or record['files']!=files or record['build']!=files[wasm]
            or prior.name!='release-'+files[wasm] or candidate['build']!=files[wasm]
            or record.get('source_build',candidate['original'])!=digest(original)
            or not isinstance(entries,list) or not entries
            or not all(isinstance(e,str) and re.fullmatch('[0-9a-f]{8}',e) for e in entries)
            or entries!=sorted(set(entries))
            or entries!=sorted(candidate.get('inherited',[])+candidate['entries'])):
        raise ValueError('changed release or original build')
    fault=candidate.get('observation',{})
    if (candidate.get('fixture') is not False or fault.get('build')!=candidate['original']
            or fault.get('category')!='candidate' or fault.get('reason') not in MISSING
            or type(fault.get('step')) is not int or fault['step']<0
            or scenes.get(fault.get('scenario'),0)<=fault['step']):
        raise ValueError('missing verified fault replay')
    if 'routes' in candidate and 'predecessor' not in record:
        raise ValueError('missing predecessor evidence')
    if 'predecessor' in record:
        # Reopening a verified bundle must not bypass the admission checks
        # for the original stop, even when the stored file hashes match.
        _linked_candidate(candidate,files[wasm])
        routes=_routes(candidate,scenes,wasm)
        frames=record.get('frames')
        if (not isinstance(frames,dict) or frames.keys()!=scenes.keys()
                or any(_frames(frames[k],n,wasm,k,routes.get(k))!=frames[k] for k,n in scenes.items())):
            raise ValueError('invalid saved replay evidence')
    return base,entries


def _check_observation(fault):
    # A stop can be useful for diagnostics even when incomplete. Only admit
    # a full guest context to the release transaction.
    def word(x):
        return type(x) is int and 0<=x<2**32
    target,rva=fault.get('target'),fault.get('rva')
    registers,stack=fault.get('registers'),fault.get('stack')
    reason,transfer=fault.get('reason'),fault.get('transfer')
    if (not word(target) or not target or not word(rva) or rva>target
            or not word(fault.get('thread'))
            or not isinstance(registers,list) or len(registers)!=9 or not all(map(word,registers))
            or not isinstance(stack,list) or len(stack)>16
            or any(not isinstance(item,list) or len(item)!=2 or not all(map(word,item))
                   or item[0]>=64 for item in stack)
            or [item[0] for item in stack]!=sorted({item[0] for item in stack})
            or fault.get('caller') is not None and not word(fault['caller'])
            or reason=='guest fault 6' and registers[8]!=target
            or reason!='guest fault 6' and registers[8]!=target and fault.get('caller')!=registers[8]):
        raise ValueError('invalid fault context')
    if transfer is None:
        raise ValueError('missing transfer evidence')
    transfer_kind(reason,transfer)


def _linked_candidate(candidate,build):
    fault=candidate.get('observation')
    if not isinstance(fault,dict):
        raise ValueError('missing fault context')
    _check_observation(fault)
    entries=candidate.get('entries')
    original=candidate.get('original')
    if (type(fault.get('step')) is not int or fault['step']<0 or type(fault.get('seed')) is not int
            or not isinstance(fault.get('scenario'),str) or not fault['scenario'].strip()
            or candidate.get('fixture') is not False or candidate.get('status')!='pending-browser'
            or not build or build!=candidate.get('build') or build==original
            or not isinstance(original,str) or not re.fullmatch('[0-9a-f]{64}',original)
            or fault.get('build')!=original or fault.get('category')!='candidate'
            or fault.get('reason') not in MISSING or not isinstance(fault.get('module'),str)
            or not fault['module'].strip() or not isinstance(fault.get('image'),str)
            or not re.fullmatch('[0-9a-f]{64}',fault['image'])
            or not isinstance(entries,list)
            or not all(isinstance(e,str) and re.fullmatch('[0-9a-f]{8}',e) for e in entries)
            or len(set(entries))!=len(entries) or f"{fault['target']:08x}" not in entries):
        raise ValueError('invalid linked candidate')
    return fault,entries


def promote(stage, root, original, wasm, required, scenes, replay):
    """Consume a private sibling stage. Project replay must launch a real browser.

    The caller owns cleanup of an unpublished stage. The installed bundle contains
    its verified entries and all artifacts behind a single atomic symlink.
    """
    stage,root=stage.resolve(strict=True),root.resolve()
    if stage==root or root.is_relative_to(stage) or not scenes or not required or not wasm:
        raise ValueError('invalid release layout or policy')
    if not callable(replay):
        raise ValueError('browser unavailable')
    files=snapshot(stage)
    candidate=json.loads((stage/'candidate.json').read_text())
    build=files.get(wasm)
    if not set(required)<=files.keys() or 'verified.json' in files:
        raise ValueError('invalid linked candidate')
    fault,entries=_linked_candidate(candidate,build)
    scenes=list(scenes)
    routes=_routes(candidate,scenes,wasm,publishing=True)
    root.mkdir(parents=True,exist_ok=True)
    current=root/'current'
    with (root/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        prior=current.resolve(strict=True) if current.is_symlink() else None
        if not prior and current.exists():
            raise ValueError('current must be a release link')
        if prior and (prior.parent!=root or prior==stage or stage.is_relative_to(prior)):
            raise ValueError('invalid current release')
        base,inherited=active_candidate(root,original,wasm)
        predecessor=_predecessor(prior,inherited)
        source_build=digest(original)
        if digest(base)!=candidate['original']:
            raise ValueError('stale base')
        if candidate.get('inherited',[])!=inherited or set(entries).intersection(inherited):
            raise ValueError('lost or duplicate verified entries')
        checked,frames={},{}
        for scene in dict.fromkeys([fault['scenario'],*scenes]):
            step=fault['step'] if scene==fault['scenario'] else 0
            rows=replay(stage,scene,fault['seed'],build)
            frames[scene]=replay_frames(rows,scene,fault['seed'],build,wasm,routes.get(scene),last_step=step)
            checked[scene]=len(frames[scene])//2
        active=current.resolve(strict=True) if current.is_symlink() else None
        if (active!=prior or snapshot(stage)!=files or digest(base)!=candidate['original']
                or digest(original)!=source_build or _predecessor(prior,inherited)!=predecessor
                or active_candidate(root,original,wasm)!=(base,inherited)):
            raise ValueError('bundle changed during replay')
        release=root/('release-'+build)
        if release.exists() or release.is_symlink():
            raise ValueError('existing release')
        manifest=stage/'verified.json'
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            link=Path(tmp)/'current'
            link.symlink_to(release.name)
            manifest.write_text(json.dumps(dict(build=build,previous=prior.name if prior else None,
                predecessor=predecessor,source_build=source_build,entries=sorted(inherited+entries),
                files=files,scenes=checked,frames=frames),sort_keys=True))
            try:
                stage.rename(release)
                try:
                    os.replace(link,current)
                except BaseException:
                    release.rename(stage)
                    raise
            except BaseException:
                manifest.unlink(missing_ok=True)
                raise
        return release


def browser_runner(script, timeout=300):
    """Invoke a project-owned Python adapter with one JSON request per scene."""
    import subprocess
    import sys
    script=Path(script).resolve(strict=True)
    if script.suffix!='.py' or not script.is_file():
        raise ValueError('expected browser adapter script')

    def run(stage,scene,seed,build):
        request=dict(stage=str(stage),scene=scene,seed=seed,build=build)
        command=[sys.executable,'-B',script]
        # subprocess.run(timeout=...) kills Python before its private fixture
        # contexts can close the browser, game server and database in order.
        with subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as child:
            try:
                output,_=child.communicate(json.dumps(request),timeout=timeout)
            except BaseException:
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.communicate(timeout=120)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.communicate()
                raise
            if child.returncode:
                raise subprocess.CalledProcessError(child.returncode,command)
            return json.loads(output)
    return run


def _predecessor(folder,entries):
    if folder is None:
        return None
    if entries:
        return digest(folder/'verified.json')
    # The original may have a loader and companion modules but no manifest.
    return snapshot(folder)


def switch_release(root, original, wasm, expected, *, restore=None):
    """Move one verified edge back or forward under the publisher's lock."""
    root=Path(root).resolve(strict=True)
    original=Path(original).resolve(strict=True)
    current=root/'current'
    if (not wasm or Path(wasm).is_absolute() or '..' in Path(wasm).parts or
            restore is not None and not re.fullmatch('[0-9a-f]{64}',restore)):
        raise ValueError('invalid release selection')
    with (root/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        active,entries=active_candidate(root,original,wasm)
        if digest(active)!=expected:
            raise ValueError('stale active build')
        prior=current.resolve(strict=True) if current.is_symlink() else None
        if restore is None:
            if not entries:
                raise ValueError('already at original build')
            child=prior
        else:
            child=root/('release-'+restore)
            if child.is_symlink() or not child.is_dir():
                raise ValueError('invalid saved release')
            _bundle(child,original,wasm)
        record=json.loads((child/'verified.json').read_text())
        candidate=json.loads((child/'candidate.json').read_text())
        name=record['previous']
        if name is None:
            parent=None
            base,inherited=original,[]
        else:
            if not name or Path(name).name!=name or name in ('.','..','current'):
                raise ValueError('invalid predecessor')
            parent=root/name
            if parent==child or parent.is_symlink() or not parent.is_dir():
                raise ValueError('invalid predecessor')
            base,inherited=_bundle(parent,original,wasm)
        if (candidate['original']!=digest(base) or candidate.get('inherited',[])!=inherited
                or 'predecessor' not in record or record['predecessor']!=_predecessor(parent,inherited)
                or restore is not None and prior!=parent):
            raise ValueError('unverified predecessor')
        target=parent if restore is None else child
        if target is None:
            # No current link means the consumer uses its external original.
            current.unlink()
            return original
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            link=Path(tmp)/'current'
            link.symlink_to(target.name)
            os.replace(link,current)
        return target/wasm


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=switch_release.__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('original',type=Path)
    parser.add_argument('wasm',choices=['web/bf2fx.wasm','v083-startup.wasm'])
    parser.add_argument('--expected',required=True,help='SHA-256 of the active Wasm')
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--rollback',action='store_true')
    mode.add_argument('--restore',metavar='SHA256',help='verified direct successor')
    args=parser.parse_args()
    print(switch_release(args.root,args.original,args.wasm,args.expected,restore=args.restore))
