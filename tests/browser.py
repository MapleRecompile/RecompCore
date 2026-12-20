"""No local server. Exercise the generated example in an isolated headless browser."""
import base64
from pathlib import Path
import shutil
import subprocess
import tempfile
import os

root = Path(__file__).resolve().parents[1]
out = root/'build/minimal'
chrome = os.environ.get('CHROME') or shutil.which('google-chrome') or shutil.which('chromium') or '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
data = base64.b64encode((out/'sample.wasm').read_bytes()).decode()
html = (out/'index.html').read_text().replace("fetch('sample.wasm')",f"fetch('data:application/wasm;base64,{data}')")
with tempfile.TemporaryDirectory() as tmp:
    page = Path(tmp)/'index.html'
    page.write_text(html)
    result = subprocess.run([chrome,'--headless','--no-first-run','--disable-background-networking',
                             '--user-data-dir='+str(Path(tmp)/'profile'),'--virtual-time-budget=5000',
                             '--dump-dom',page.as_uri()],capture_output=True,text=True,timeout=35)
    if result.returncode or '<output>35 + 7 = 42</output>' not in result.stdout:
        raise SystemExit(f'Chrome failed ({result.returncode}): {result.stderr[-500:]}')
    print('Chrome Wasm sample passed')
