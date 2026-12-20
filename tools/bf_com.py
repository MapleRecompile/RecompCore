"""Compare registered ReBF2 COM vtable slots with MinGW's i686 declarations."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def registrations(bf):
    source=(bf/'web/d3d9.mjs').read_text()
    marker='    function object(type,names,words,run){'
    if source.count(marker)!=1:
        raise ValueError('unexpected COM registration hook')
    hook="""
        if(names.length!==words.length)throw Error('invalid registration '+type)
        console.log('COM '+JSON.stringify([type,names,words]))
"""
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        (root/'web').mkdir()
        (root/'tests').mkdir()
        (root/'web/d3d9.mjs').write_text(source.replace(marker,marker+hook))
        shutil.copyfile(bf/'web/input.mjs',root/'web/input.mjs')
        found={}
        for suite in ['d3d9','device_reset','input']:
            script=root/'tests'/(suite+'.mjs')
            shutil.copyfile(bf/'tests'/script.name,script)
            if suite=='device_reset':
                with script.open('a') as f:
                    f.write("""
put(1200,0xa65b8071)
put(1204,0x9c6b4cb0)
assert.equal(guestVideo.coCreate(1200,1204,1208),0)
ok(get(1208),4,1212)
ok(get(1212),2)
ok(get(1208),2)
""")
            lines=subprocess.check_output(['node',script],cwd=root,text=True,timeout=45)
            for line in lines.splitlines():
                if not line.startswith('COM '):
                    continue
                owner,names,words=json.loads(line[4:])
                for slot,(name,n) in enumerate(zip(names,words,strict=True)):
                    key=owner.lower()+'!'+name
                    if found.setdefault(key,(slot,n))!=(slot,n):
                        raise ValueError('inconsistent COM registration '+key)
        return found


def check(bf,declarations):
    found=registrations(bf)
    verified={}
    for key,signature in declarations.items():
        if len(signature)!=4 or signature[3]=='cdecl' or '::' in key:
            continue
        _,params,widths,slot=signature
        expected=(slot,sum(widths)//32)
        if found.get(key)!=expected:
            raise ValueError((key,found.get(key),expected))
        verified[key]='web/input.mjs' if key.startswith('idirectinput') else 'web/d3d9.mjs'
    return verified


if __name__=='__main__':
    data=Path(__file__).resolve().parents[1]/'docs/baselines/win32-x86.json'
    print(len(check(Path(sys.argv[1]),json.loads(data.read_text()))),'COM methods checked')
