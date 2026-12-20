"""Install the consumer's pinned Core from a local Git checkout without fetching."""
import argparse
from pathlib import Path
import subprocess

def git(root,*args):
    return subprocess.check_output(['git','-C',root,*args],text=True).strip()

def install(source, project):
    rev=(project/'tools/recompcore.rev').read_text().strip()
    if len(rev)!=40 or any(c not in '0123456789abcdef' for c in rev):
        raise ValueError('invalid Core lock')
    git(source,'cat-file','-e',rev+'^{commit}')
    dest=project/'third_party/RecompCore'
    if dest.exists():
        if not (dest/'.git').is_dir() or git(dest,'status','--porcelain'):
            raise ValueError(f'not a clean checkout: {dest}')
        if git(dest,'rev-parse','HEAD')==rev:
            return
        git(dest,'fetch','--no-tags',str(source),rev)
    else:
        dest.parent.mkdir(parents=True,exist_ok=True)
        subprocess.run(['git','clone','--local','--no-checkout',source,dest],check=True)
    git(dest,'checkout','--detach',rev)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('consumer',type=Path)
    args=parser.parse_args()
    install(Path(__file__).resolve().parents[1],args.consumer.resolve())
