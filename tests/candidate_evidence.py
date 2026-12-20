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
            record=dict(reason='guest fault 6',regs=[0]*8+[pc],steps=123,thread=5,build=sha,
                        last=0x401010,callers=[[0,0],[2,pc]])
            raw.write_text(json.dumps(dict(records=[record])))
        else:
            raw.write_text(f'S3_STOP unknown_indirect_call {pc:08x} 00401010\n'
                           f'S3_BUILD {sha}\nS3_THREAD 5\nS3_REG '+('00000000 '*8)+
                           f'fs=0 flags=0\nS3_STACK 00000000 00000000 {pc:08x}\n'
                           'S3_COUNTER instructions=123 fallback=0\n')
        result=subprocess.run(command,cwd=root,env=env,capture_output=True,text=True)
        if result.returncode or 'Already present' not in result.stdout:
            raise RuntimeError(result.stdout+result.stderr[-900:])
        path,=journal.glob('*.json')
        fault=json.loads(path.read_text())
        assert (fault['build'],fault['thread'],fault['instructions'],fault['target'])==(sha,5,123,pc)
        assert (fault['scenario'],fault['step'],fault['seed'])==('return',7,91)
        assert fault['module']==Path(config['image']).name and fault['category']=='candidate'
        assert fault['caller']==0x401010 and fault['stack']==[[2,pc]]
        assert fault['registers']==[0]*8+([pc] if root==bf else [0x401010])
        assert fault['transfer']==('dispatch' if root==bf else 'indirect_call')
        with (root/config['image']).open('rb') as stream:
            assert fault['image']==hashlib.file_digest(stream,'sha256').hexdigest()
        first=path.read_bytes()
        repeat=command.copy()
        repeat[repeat.index('--step')+1]='8'
        subprocess.run(repeat,cwd=root,env=env,check=True,stdout=subprocess.DEVNULL)
        assert list(journal.iterdir())==[path] and path.read_bytes()==first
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
        def replay_request(scene,step,seed):
            args=publish.copy()
            for name,value in [('--scenario',scene),('--step',step),('--seed',seed)]:
                args[args.index(name)+1]=str(value)
            return subprocess.run(args,cwd=root,env=env,capture_output=True,text=True)
        scene,count=('return-menu',11) if root==bf else ('audio',6)
        for invalid in [('unknown',0,0),(scene,-1,0),(scene,count,0),(scene,0,2**32 if root==bf else 1)]:
            result=replay_request(*invalid)
            if result.returncode==0 or 'unsupported replay scenario' not in result.stderr:
                raise RuntimeError(result.stdout+result.stderr[-900:])
        result=replay_request(scene,count-1,0)
        if result.returncode==0 or 'matching Worker build observation' not in result.stderr:
            raise RuntimeError(result.stdout+result.stderr[-900:])
        if root==bf:
            record['build']=sha
            raw.write_text(json.dumps(dict(records=[record])))
            result=replay_request('startup',0,0)
            if not result.returncode or 'requires the observed guest seed' not in result.stderr:
                raise RuntimeError(result.stdout+result.stderr[-900:])
            record['seed']=4294967295
            raw.write_text(json.dumps(dict(records=[record])))
            result=replay_request('startup',0,0)
            if not result.returncode or 'guest seed mismatch' not in result.stderr:
                raise RuntimeError(result.stdout+result.stderr[-900:])
            auto=command.copy()
            auto[auto.index(journal)]=tmp/'automatic'
            del auto[auto.index('--seed'):auto.index('--seed')+2]
            subprocess.run(auto,cwd=root,env=env,check=True,stdout=subprocess.DEVNULL)
            saved,=(tmp/'automatic').glob('*.json')
            assert json.loads(saved.read_text())['seed']==record['seed']
        assert not (tmp/'releases').exists()
        assert not out.exists()
        print(root.name,'versioned observation, replay parameters, terminal rejection OK')
