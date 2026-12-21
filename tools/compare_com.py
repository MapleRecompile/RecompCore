"""Replay identical DirectInput and OLE calls against both ReBF2 hosts."""
import argparse
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

if __package__:
    from .compare_dispatch import BASE, digest, sources
else:
    from compare_dispatch import BASE, digest, sources

REFERENCE='27f19855636dac9671bcfa4416fdb51ba29ae0d8'
TEST=BASE.parents[1]/'tests/com_lifetime.mjs'
QUEUE=TEST.with_name('com_queue.mjs')


def compare(project):
    project=project.resolve()
    archive=subprocess.check_output(['git','archive',REFERENCE,'web','tests/guest_dispatch.mjs'],cwd=project)
    with tempfile.TemporaryDirectory(prefix='core-com-') as tmp:
        root=Path(tmp)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(root,filter='data')
        (root/'build').mkdir()
        (root/'build/web').symlink_to(project/'build/web',target_is_directory=True)
        def capture():
            result=json.loads(subprocess.check_output(['node',TEST,root]))
            result['texture']=json.loads(subprocess.check_output(['node',QUEUE,root,'--replay']))
            return result
        old=sources(root/'web')
        left=capture()
        shutil.rmtree(root/'web')
        shutil.copytree(project/'web',root/'web')
        new=sources(root/'web')
        right=capture()
        if left['wasm']!=json.loads((BASE/'bf-import-parity.json').read_text())['wasm']:
            raise ValueError('unexpected guest binary')
        if left!=right:
            raise ValueError('COM lifetime mismatch')
        rows=left['rows']
        if len(rows)!=16 or sum(row[2]==2 for row in rows)!=3:
            raise ValueError('incomplete COM lifetime replay')
        texture=left['texture']
        if len(texture)!=14 or sum(row[0]=='queue' for row in texture)!=4:
            raise ValueError('incomplete texture replay')
        return dict(reference=REFERENCE,old=old,new=new,wasm=left['wasm'],
                    fixture=digest(TEST.read_bytes()),calls=len(rows),
                    trace=digest(json.dumps(rows).encode()),texture_calls=len(texture),
                    texture_fixture=digest(QUEUE.read_bytes()),texture_trace=digest(json.dumps(texture).encode()))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    result=compare(args.project)
    path=BASE/'bf-com-lifetime.json'
    if args.write:
        path.write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
    elif result!=json.loads(path.read_text()):
        raise ValueError('stale COM lifetime report')
    print(result['calls']+result['texture_calls'],'matched COM calls')
