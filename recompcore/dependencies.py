"""Read-only dependency resolution. Never install or fetch on import."""
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
REVISION = "4a7da07447e59f02491484c17e4b35543f50f3dd"


def checked_kit(fallback=None):
    local = ROOT / 'vendor/recomp-kit'
    default = local if local.exists() or fallback is None else fallback
    path = Path(os.environ.get('RECOMP_KIT_ROOT', default)).resolve()
    if not (path / '.git').exists() or not (path / 'tools/recomp/translate.py').is_file():
        raise FileNotFoundError(f'Missing recomp-kit at {path}')
    def git(*args):
        return subprocess.check_output(['git', '-C', path, *args], text=True).strip()
    if git('rev-parse', 'HEAD') != REVISION or git('status', '--porcelain'):
        raise ValueError(f'Expected clean recomp-kit {REVISION} at {path}')
    return path
