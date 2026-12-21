"""Run the same frozen guest dispatch fixtures against two isolated ReBF2 hosts."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

REFERENCE='ff0ca182031acc23ba180b23bc0229917f67b863'
# Frozen eight-suite report from Core 81e2c45, including all mapping inputs.
REFERENCE_REPORT='2da78e9f0d4adee1efbfc3a9a2381cbc5079c40e3276a5429e1cd24289125034'
SUITES=('kernel','crt','user','system','audio','codec','winsock','optional')
BASE=Path(__file__).resolve().parents[1]/'docs/baselines'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sources(folder):
    return digest(json.dumps({p.relative_to(folder).as_posix():digest(p.read_bytes())
                              for p in sorted(folder.rglob('*')) if p.is_file()},sort_keys=True).encode())


def compare(left,right,wasm):
    if set(left)!=set(SUITES) or set(right)!=set(SUITES):
        raise ValueError('incomplete dispatch pair')
    summary={}
    for name in SUITES:
        before,after=left[name],right[name]
        if before!=after or before['wasm']!=wasm:
            raise ValueError('dispatch mismatch '+name)
        counts=before['counts']
        if (not counts or counts.keys()!=before['words'].keys()
                or any(type(n) is not int or n<=0 for n in counts.values())
                or any(type(n) is not int or n<0 for n in before['words'].values())
                or len(before['trace'])!=64 or len(bytes.fromhex(before['trace']))!=32):
            raise ValueError('invalid dispatch evidence '+name)
        summary[name]=dict(interfaces=len(counts),calls=sum(counts.values()),trace=before['trace'],
                           signature=digest(json.dumps(before,sort_keys=True).encode()))
    return summary


def verify_reference(report,vectors,expected=REFERENCE_REPORT):
    if report['kernel'].get('mapping_vectors')!=digest(vectors):
        raise ValueError('missing or changed frozen file mapping cases')
    if digest(json.dumps(report,sort_keys=True).encode())!=expected:
        raise ValueError('frozen dispatch result differs from the previous release')


def run(project):
    project=project.resolve()
    assets=project/'build/web'
    wasm=json.loads((BASE/'bf-import-parity.json').read_text())['wasm']
    tests=['tests/'+s+'_dispatch.mjs' for s in (*SUITES,'guest')]
    archive=subprocess.check_output(['git','archive',REFERENCE,'web',*tests],cwd=project)
    with tempfile.TemporaryDirectory(prefix='core-dispatch-') as tmp:
        root=Path(tmp)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(root,filter='data')
        (root/'build').mkdir()
        (root/'build/web').symlink_to(assets,target_is_directory=True)
        fixture=sources(root/'tests')
        vectors=(BASE.parents[1]/'tests/mapping_cases.json').read_bytes()
        def capture():
            results={}
            for suite in SUITES:
                command=['node','tests/'+suite+'_dispatch.mjs']
                if suite=='kernel':
                    command.append('--mapping-cases')
                data=vectors if suite=='kernel' else b''
                results[suite]=json.loads(subprocess.check_output(command,cwd=root,input=data))
            return results
        old=sources(root/'web')
        left=capture()
        verify_reference(left,vectors)
        shutil.rmtree(root/'web')
        shutil.copytree(project/'web',root/'web')
        new=sources(root/'web')
        right=capture()
        if fixture!=sources(root/'tests') or new!=sources(project/'web'):
            raise ValueError('dispatch inputs changed')
        return dict(reference=REFERENCE,wasm=wasm,tests=fixture,old=old,new=new,
                    mapping_vectors=digest(vectors),report=REFERENCE_REPORT,suites=compare(left,right,wasm))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    data=run(args.project)
    path=BASE/'bf-dispatch-sharing.json'
    if args.write:
        path.write_text(json.dumps(data,sort_keys=True,indent=2)+'\n')
    elif json.loads(path.read_text())!=data:
        raise ValueError('stale dispatch pair')
    print(len(SUITES),'suites',sum(v['calls'] for v in data['suites'].values()),'matched calls')
