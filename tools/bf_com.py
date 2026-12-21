"""Compare registered ReBF2 COM vtable slots with MinGW's i686 declarations."""
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def registrations(bf,checks=None):
    source=(bf/'web/d3d9.mjs').read_text()
    from tools.sync_web import render
    if source.count(render('managed'))!=1:
        raise ValueError('managed resource adapter differs from Core')
    if (source.count(render('com'))!=1 or source.count('=coreCom({guest,span,put,interfaces})')!=1
            or '.refs' in source.replace(render('com'),'') or 'value=queryInterface(ptr,arg(1),arg(2))' not in source):
        raise ValueError('COM lifetime adapter differs from Core')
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
        for suite in ['d3d9','device_reset','input','managed_resources']:
            script=root/'tests'/(suite+'.mjs')
            shutil.copyfile(bf/'tests'/script.name,script)
            if suite in ('d3d9','input','managed_resources') and checks is not None:
                instrumented,count=re.subn(r'assert[.]equal\(call\(([^;\n]+)\),(0x[0-9a-f]+|[0-9]+)\)',
                    r'checkResult(\2,\1)',script.read_text())
                if not count:
                    raise ValueError('no explicit result assertions in '+suite)
                script.write_text(instrumented+'''
function checkResult(expected,ptr,slot,...args){
    const name=imports.get(get(get(ptr)+slot*4))
    const actual=call(ptr,slot,...args)
    assert.equal(actual,expected)
    console.log('RESULT '+JSON.stringify([name,slot,args.length+1]))
}
''')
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
                if line.startswith('RESULT ') and checks is not None:
                    (owner,name),slot,words=json.loads(line[7:])
                    key=owner.lower()+'!'+name
                    if found.get(key)!=(slot,words):
                        raise ValueError('unexpected tested method '+key)
                    if suite!='managed_resources' or name=='PreLoad':
                        checks[key,suite]+=1
                if not line.startswith('COM '):
                    continue
                owner,names,words=json.loads(line[4:])
                for slot,(name,n) in enumerate(zip(names,words,strict=True)):
                    key=owner.lower()+'!'+name
                    if found.setdefault(key,(slot,n))!=(slot,n):
                        raise ValueError('inconsistent COM registration '+key)
        return found


def check(bf,declarations,checks=None):
    found=registrations(bf,checks)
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
