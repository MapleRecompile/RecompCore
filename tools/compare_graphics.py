"""Compare archived graphics fixtures on pre-migration and current BF2 adapters."""
import argparse
from collections import Counter
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

if __package__:
    from .compare_com import BASE, REFERENCE, digest, sources
else:
    from compare_com import BASE, REFERENCE, digest, sources

SUITES=('input','device_reset','managed_resources','d3d9')
HOOK=BASE.parents[1]/'tests/graphics_dispatch.mjs'


def compare(project):
    project=project.resolve()
    tests=['tests/'+s+'.mjs' for s in (*SUITES,'guest_dispatch')]
    archive=subprocess.check_output(['git','archive',REFERENCE,'web',*tests],cwd=project)
    with tempfile.TemporaryDirectory(prefix='core-graphics-') as tmp:
        root=Path(tmp)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(root,filter='data')
        (root/'build').mkdir()
        (root/'build/web').symlink_to(project/'build/web',target_is_directory=True)
        shutil.copyfile(HOOK,root/'tests'/HOOK.name)
        for name in SUITES:
            script=root/'tests'/(name+'.mjs')
            src=script.read_text()
            marker="import {graphics} from '../web/d3d9.mjs'"
            if src.count(marker)!=1:
                raise ValueError('changed graphics fixture '+name)
            script.write_text(src.replace(marker,"import {graphics,report} from './graphics_dispatch.mjs'")+'\nreport()\n')
        fixture=sources(root/'tests')
        wasm=json.loads((BASE/'bf-import-parity.json').read_text())['wasm']
        def capture():
            reports={}
            for name in SUITES:
                data=json.loads(subprocess.check_output(['node','tests/'+name+'.mjs'],cwd=root))
                if data['wasm']!=wasm or not data['rows']:
                    raise ValueError('wrong guest or empty trace '+name)
                reports[name]=data['rows']
            return reports
        old=sources(root/'web')
        left=capture()
        shutil.rmtree(root/'web')
        shutil.copytree(project/'web',root/'web')
        new=sources(root/'web')
        right=capture()
        if new!=sources(project/'web') or fixture!=sources(root/'tests'):
            raise ValueError('graphics inputs changed during replay')
        suites={}
        for name,rows in left.items():
            for i,(a,b) in enumerate(zip(rows,right[name],strict=True)):
                if a!=b:
                    raise ValueError(('different graphics return',name,i,a[0]))
            suites[name]=dict(trace=digest(json.dumps(rows).encode()),
                              host=Counter(r[0] for r in rows if r[1]=='hostSlow'),
                              queued=Counter(r[0] for r in rows if r[1]=='queued'))
        return dict(reference=REFERENCE,old=old,new=new,wasm=wasm,fixture=fixture,suites=suites)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    result=compare(args.project)
    path=BASE/'bf-graphics-pair.json'
    if args.write:
        path.write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
    elif result!=json.loads(path.read_text()):
        raise ValueError('stale graphics pair')
    for name,s in result['suites'].items():
        print(name,sum(s['host'].values()),sum(s['queued'].values()))
