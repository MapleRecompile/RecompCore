"""Copy to consumer tools/. Explicit developer paths take priority."""
import os
from pathlib import Path
import subprocess
import sys

BASE = Path(__file__).resolve().parents[1]
DEFAULT = BASE / 'third_party/RecompCore'


def activate():
    override = os.environ.get('RECOMP_CORE_ROOT')
    if override is None and not DEFAULT.exists():
        return None  # standalone exported source checkout
    path = Path(override or DEFAULT).resolve()
    if override == '' or not (path / 'recompcore/dependencies.py').is_file():
        raise ValueError(f'Invalid RecompCore path: {path}')
    if override is None:
        pin = (BASE / 'tools/recompcore.rev').read_text().strip()
        actual = subprocess.check_output(['git', '-C', path, 'rev-parse', 'HEAD'], text=True).strip()
        dirty = subprocess.check_output(['git', '-C', path, 'status', '--porcelain'], text=True)
        if actual != pin or dirty:
            raise ValueError(f'Expected RecompCore {pin} at {path}, got {actual}')
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
    return path
