"""Verify an isolated linked candidate before installing a standalone release."""
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile
from .release import digest
from .diagnostics import MISSING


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
        if (row.get('scene')!=scene or row.get('mode')!=mode or row.get('build')!=build
                or type(row.get('index')) is not int or row['index']!=i%length
                or type(row.get('seed')) is not int or row['seed']!=seed
                or row.get('passed') is not True or row.get('browser') is not True):
            raise ValueError('invalid browser results')
    return length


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
    if (record['files']!=files or record['build']!=files[wasm]
            or prior.name!='release-'+files[wasm] or candidate['build']!=files[wasm]
            or record.get('source_build',candidate['original'])!=digest(original)
            or not isinstance(entries,list) or not entries
            or not all(isinstance(e,str) and re.fullmatch('[0-9a-f]{8}',e) for e in entries)
            or entries!=sorted(set(entries))
            or entries!=sorted(candidate.get('inherited',[])+candidate['entries'])):
        raise ValueError('changed release or original build')
    return base,entries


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
    fault=candidate['observation']
    entries=candidate['entries']
    build=files.get(wasm)
    if (type(fault['step']) is not int or fault['step']<0 or type(fault['seed']) is not int
            or not isinstance(fault['scenario'],str) or not fault['scenario'].strip()
            or candidate.get('fixture') is not False or candidate['status']!='pending-browser'
            or not build or build!=candidate.get('build') or build==candidate['original']
            or not set(required)<=files.keys() or 'verified.json' in files
            or fault['build']!=candidate['original'] or fault['category']!='candidate'
            or fault['reason'] not in MISSING or not fault['module']
            or not re.fullmatch('[0-9a-f]{64}',fault['image'])
            or not isinstance(entries,list) or len(set(entries))!=len(entries)
            or not all(re.fullmatch('[0-9a-f]{8}',entry) for entry in entries)
            or f"{fault['target']:08x}" not in entries):
        raise ValueError('invalid linked candidate')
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
        source_build=digest(original)
        if digest(base)!=candidate['original']:
            raise ValueError('stale base')
        if candidate.get('inherited',[])!=inherited or set(entries).intersection(inherited):
            raise ValueError('lost or duplicate verified entries')
        checked={}
        for scene in dict.fromkeys([fault['scenario'],*scenes]):
            step=fault['step'] if scene==fault['scenario'] else 0
            rows=replay(stage,scene,fault['seed'],build)
            checked[scene]=check_replay(rows,scene,fault['seed'],step,build)
        active=current.resolve(strict=True) if current.is_symlink() else None
        if (active!=prior or snapshot(stage)!=files or digest(base)!=candidate['original']
                or digest(original)!=source_build or active_candidate(root,original,wasm)!=(base,inherited)):
            raise ValueError('bundle changed during replay')
        release=root/('release-'+build)
        if release.exists() or release.is_symlink():
            raise ValueError('existing release')
        manifest=stage/'verified.json'
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            link=Path(tmp)/'current'
            link.symlink_to(release.name)
            manifest.write_text(json.dumps(dict(build=build,previous=prior.name if prior else None,
                source_build=source_build,entries=sorted(inherited+entries),files=files,scenes=checked),sort_keys=True))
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
