"""Isolated Wasm rebuilds. An atomic pointer selects the bundle and its manifest."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from .entries import verify_table


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def compile_units(sources, flags, headers, revision, cache, link_flags, output):
    cache.mkdir(exist_ok=True,parents=True)
    version=subprocess.check_output(['em++','--version'],text=True)
    common=[version,revision,list(map(str,flags)),[(p.name,digest(p)) for p in headers]]
    objects=[]
    for src in sources:
        key=hashlib.sha256(json.dumps([common,src.name,digest(src)]).encode()).hexdigest()
        obj=cache/(key+'.o')
        if not obj.exists():
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                part=Path(tmp)/'unit.o'
                subprocess.run(['em++',*flags,'-c',src,'-o',part],check=True)
                part.replace(obj)
        objects.append(obj)
    subprocess.run(['em++',*objects,*link_flags,'-o',output],check=True)


def publish(root, module, fault, validate, build, replay, *, fixture=False):
    if fault.category!='candidate' or (module.name,module.digest)!=(fault.module,fault.image):
        raise ValueError('not a matching entry candidate')
    if module.va(fault.rva)!=fault.target or not validate(fault.target):
        raise ValueError('invalid instruction boundary')
    root.mkdir(parents=True,exist_ok=True)
    with (root/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        current=root/'current'
        old=current.resolve(strict=True)
        if old.parent!=root.resolve():
            raise ValueError('unexpected release path')
        manifest=json.loads((old/'manifest.json').read_text())
        if manifest['image']!=module.digest or manifest['module']!=module.name:
            raise ValueError('image changed')
        if digest(old/'app.wasm')!=fault.build or manifest.get('build',fault.build)!=fault.build:
            raise ValueError('stale build')
        known=set(manifest['entries'])
        if len(known)!=len(manifest['entries']):
            raise ValueError('duplicate entry in active manifest')
        if fault.rva in known:
            return old
        stage=Path(tempfile.mkdtemp(prefix='release-',dir=root))
        link=root/'.next'
        try:
            expected,actual=build(old,stage,fault)
            expected,actual=list(expected),list(actual)
            if (len(set(actual))!=len(actual) or len(set(expected))!=len(expected)
                    or not known|{fault.rva} <= set(expected)):
                raise ValueError('duplicate or missing entry')
            verify_table(set(expected),set(actual))
            for rva in actual:
                module.va(rva)
            artifact=stage/'app.wasm'
            sha=digest(artifact)
            manifest.update(entries=sorted(actual),build=sha,previous=old.name)
            (stage/'manifest.json').write_text(json.dumps(manifest,sort_keys=True))
            result=replay(stage,fault)
            if result!='browser' and not (fixture and result=='fixture' and manifest.get('fixture') is True):
                raise ValueError('browser regression required')
            if digest(artifact)!=sha or json.loads((stage/'manifest.json').read_text())!=manifest:
                raise ValueError('bundle changed during test')
            link.symlink_to(stage.name)
            os.replace(link,current)
            return stage
        except BaseException:
            if current.resolve()!=stage.resolve():
                shutil.rmtree(stage)
            raise
        finally:
            if link.is_symlink():
                link.unlink()


def recover_scenario(root, module, observe, validate, build, replay, *, limit=4, fixture=False):
    """Observe one failure per run. Only independently verified bundles can advance."""
    if limit < 1:
        raise ValueError('invalid repair limit')
    previous = None
    for attempt in range(limit+1):
        active = (root/'current').resolve(strict=True)
        fault = observe(active)
        if fault is None:
            return active
        if fault.key == previous:
            raise RuntimeError('unchanged entry after retry')
        if attempt == limit:
            raise RuntimeError('repair budget exhausted')
        previous = fault.key
        publish(root,module,fault,validate,build,replay,fixture=fixture)
