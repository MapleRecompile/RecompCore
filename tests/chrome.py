"""Run a self-contained fixture in a fresh profile, waiting for async GPU work."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def browser(script, *, url=None, timeout_seconds=40, **inputs):
    chrome = (os.getenv('CHROME') or shutil.which('google-chrome') or shutil.which('chromium')
              or '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    with tempfile.TemporaryDirectory(prefix='core-browser-') as directory:
        page = Path(directory)/'test.html'
        page.write_text('<!doctype html><meta charset=utf-8><body><script type=module>\n'
                        'window.result=(async()=>{\nconst inputs=' + json.dumps(inputs) + ';\n'
                        + script + '\n})();</script>')
        result = subprocess.run(['node', ROOT/'tests/chrome.cjs', chrome, directory, url or page.as_uri(), str(timeout_seconds)],
                                text=True, capture_output=True, timeout=timeout_seconds+10)
        if result.returncode:
            raise RuntimeError(result.stderr[-1500:])
        return json.loads(result.stdout)
