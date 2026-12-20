"""Run the consumer CLIs on already-linked targets, without writing builds."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

core=Path(__file__).resolve().parents[1]
bf,maple=[Path(p).resolve() for p in sys.argv[1:]]
env=dict(os.environ,RECOMP_CORE_ROOT=str(core),PYTHONDONTWRITEBYTECODE='1')

for root,tool,wasm,flag in (
    (bf,'tools/wasm_candidate.py','build/web/bf2fx.wasm','--probe'),
    (maple,'tools/s6/wasm_candidate.py','build/wasm/bin/v083-startup.wasm','--log')):
    with tempfile.TemporaryDirectory() as folder:
        tmp=Path(folder)
        with (root/wasm).open('rb') as f:
            sha=hashlib.file_digest(f,'sha256').hexdigest()
        config=json.loads((root/'tools/recovery-fixture.json').read_text())
        pc=config['pc']
        raw=tmp/'input'
        out=tmp/'staged'
        journal=tmp/'faults'
        command=[sys.executable,tool,flag,raw,'--wasm-sha256',sha,'--diagnostics',journal,
                 '--out',out,'--step','7','--seed','91','--scenario','return']
        if root==bf:
            record=dict(reason='guest fault 6',regs=[0]*8+[pc],steps=123,thread=5,build=sha)
            raw.write_text(json.dumps(dict(records=[record])))
        else:
            raw.write_text(f'S3_STOP unknown_indirect_call {pc:08x} 00401010\n'
                           'S3_THREAD 5\nS3_COUNTER instructions=123 fallback=0\n')
        result=subprocess.run(command,cwd=root,env=env,capture_output=True,text=True)
        if result.returncode or 'Already present' not in result.stdout:
            raise RuntimeError(result.stdout+result.stderr[-900:])
        path,=journal.glob('*.json')
        fault=json.loads(path.read_text())
        assert (fault['build'],fault['thread'],fault['instructions'],fault['target'])==(sha,5,123,pc)
        assert (fault['scenario'],fault['step'],fault['seed'])==('return',7,91)
        assert fault['module']==Path(config['image']).name and fault['category']=='candidate'
        if root==bf:
            record['build']='0'*64
            raw.write_text(json.dumps(dict(records=[record])))
            expected='stale observation'
        else:
            raw.write_text(raw.read_text()+'S3_STOP changed_or_unmapped_code 00000000 00401010\n')
            expected='last stop cannot be repaired: memory'
        result=subprocess.run(command,cwd=root,env=env,capture_output=True,text=True)
        if result.returncode==0 or expected not in result.stderr:
            raise RuntimeError(result.stdout+result.stderr[-900:])
        if root==bf:
            record.pop('build')
            raw.write_text(json.dumps(dict(records=[record])))
        else:
            raw.write_text(f'S3_STOP unknown_indirect_call {pc:08x} 00401010\nS3_THREAD 5\n')
        publish=[*command,'--link','--browser-runner',tmp/'absent.py','--release-root',tmp/'releases']
        result=subprocess.run(publish,cwd=root,env=env,capture_output=True,text=True)
        if result.returncode==0 or 'matching Worker build observation' not in result.stderr:
            raise RuntimeError(result.stdout+result.stderr[-900:])
        assert not (tmp/'releases').exists()
        assert not out.exists()
        print(root.name,'versioned observation, replay parameters, terminal rejection OK')
