"""Offline JS host and Wasm A/B with a temporary profile and no game server."""
from pathlib import Path
from collections import Counter
import hashlib
import json
import os
import shlex
import shutil
import subprocess


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def launch(project,folder,binary):
    folder.mkdir()
    tools=folder/'tools'
    (tools/'s7').mkdir(parents=True)
    (tools/'bin/s7/build/bin').mkdir(parents=True)
    for name in ('s1','s8','node_modules','bin/s3'):
        (tools/name).symlink_to(project/'tools'/name)
    (folder/'profiles').symlink_to(project/'profiles')
    (tools/'bin/s7/index.json').symlink_to(project/'tools/bin/s7/index.json')
    shutil.copytree(project/'web',folder/'web')
    shutil.copyfile(project/'tools/s7/gateway.mjs',tools/'s7/gateway.mjs')
    # Use the offline Worker directly, skipping the dispatch microbenchmarks.
    script=(project/'tools/s7/serve.mjs').read_text()
    script=script.replace("const direct=play && !diagnose","const direct=true")
    (tools/'s7/serve.mjs').write_text(script)
    page=folder/'web/page.js'
    page.write_text(page.read_text().replace("params.has('entryDiagnostics')",'true').replace('diagnose ? [false,true] : [true]', '[true]'))
    name='v083-startup'
    dest=tools/'bin/s7/build/bin'
    (dest/(name+'.wasm')).symlink_to(binary/(name+'.wasm'))
    glue=(binary/(name+'.js')).read_text()
    if glue.count('var ENV = {};')!=1:
        raise ValueError('unexpected Emscripten environment')
    (dest/(name+'.js')).write_text(glue.replace('var ENV = {};','var ENV = {V083_TRACE_RESOLUTIONS:"1"};'))
    worker=folder/'web/worker.js'
    script=worker.read_text().replace('        const print = line => {', '''        const counts=[],lookups=[]
        const print = line => {
            if(line.startsWith('S11_RESOLVE '))lookups.push(line)
            if(line.startsWith('S8_API ')||line.startsWith('S8_BOUNDARY '))counts.push(line)''')
    script=script.replace('postMessage({exit,milestones,','postMessage({exit,counts,lookups,milestones,')
    worker.write_text(script)
    server=tools/'s7/serve.mjs'
    server.write_text(server.read_text().replace('text.length>16384','text.length>524288'))
    output=subprocess.run(['node',server,'--test'],cwd=folder,capture_output=True,text=True)
    if output.returncode:
        raise RuntimeError(output.stdout[-1100:]+output.stderr[-500:])
    reports=[json.loads(line) for line in output.stdout.splitlines() if line.startswith('{"passes":')]
    if len(reports)!=1:
        raise RuntimeError(output.stdout[-900:])
    guest,=reports[0]['passes']
    if guest['exit']!=0 or 'S6_MODAL connection_error' not in guest['milestones']:
        raise ValueError(guest['milestones'])
    if guest['sha']!=digest(binary/(name+'.wasm')):
        raise ValueError('unexpected Wasm')
    print('offline',guest['sha'],guest['milestones'],len(guest['counts']),len(guest['lookups']),flush=True)
    return guest


def compare(project,build,objects,events=None):
    base=project/'build/wasm'
    commands=subprocess.check_output(['ninja','-t','commands','v083-startup'],cwd=base,text=True)
    line,=[x for x in commands.splitlines() if ' -o bin/v083-startup.js ' in x]
    args=shlex.split(line.split(' && ')[1])
    if Path(args[0]).name!='em++':
        raise ValueError('unexpected linker')
    args[args.index('-o')+1]=str(build/'v083-startup.js')
    for obj in objects:
        args[args.index(obj)]=str(build/obj)
    def inputs():
        return [digest(base/item) for item in args if item.endswith(('.o','.a'))]
    before=inputs()
    subprocess.run(args,cwd=base,check=True,env=dict(os.environ,BINARYEN_CORES='1'))
    if before!=inputs():
        raise ValueError('objects changed during relink')
    reference=build/'reference'
    reference.mkdir()
    legacy=args.copy()
    legacy[legacy.index(str(build/objects[0]))]=objects[0]
    legacy[legacy.index('-o')+1]=str(reference/'v083-startup.js')
    kernel=digest(base/objects[0])
    subprocess.run(legacy,cwd=base,check=True,env=dict(os.environ,BINARYEN_CORES='1'))
    if before!=inputs() or kernel!=digest(base/objects[0]):
        raise ValueError('objects changed during reference link')
    old=launch(project,build/'old',reference)
    new=launch(project,build/'new',build)
    def inspect(guest):
        counts=Counter()
        for line in guest['counts']:
            if line.startswith('S8_API '):
                _,name,n=line.split()
                counts[name]+=int(n)
        total,=[int(line.split()[1].split('=')[1]) for line in guest['counts'] if line.startswith('S8_BOUNDARY ')]
        if not counts or sum(counts.values())!=total or not guest['lookups']:
            raise ValueError('incomplete import trace')
        steps,=[line for line in guest['milestones'] if line.startswith('S3_COUNTER ')]
        if not steps.endswith(' fallback=0'):
            raise ValueError(steps)
        return counts
    def differences(left,right):
        x,y=inspect(left),inspect(right)
        print('call differences', {name:(x[name],y[name]) for name in x.keys()|y.keys() if x[name]!=y[name]},flush=True)
        print('resolution differences',len(Counter(left['lookups'])-Counter(right['lookups'])),
              len(Counter(right['lookups'])-Counter(left['lookups'])),flush=True)
        return x!=y or sorted(left['lookups'])!=sorted(right['lookups']) or left['milestones']!=right['milestones']
    changed=differences(old,new)
    if events:
        Path(events).write_text('\n'.join(new['lookups']+new['counts'])+'\n')
    if changed:
        repeat=launch(project,build/'repeat',reference)
        differences(old,repeat)
        raise ValueError('offline traces differ')


if __name__=='__main__':
    import argparse
    import tempfile
    parser=argparse.ArgumentParser(description='Verify an isolated ReMaple Worker boot and loaded Wasm digest.')
    parser.add_argument('project',type=Path)
    parser.add_argument('--binary',type=Path,help='directory with the paired startup JS and Wasm')
    args=parser.parse_args()
    project=args.project.resolve()
    binary=(args.binary or project/'build/wasm/bin').resolve()
    with tempfile.TemporaryDirectory(prefix='core-maple-diagnostic-') as private:
        result=launch(project,Path(private)/'client',binary)
        for marker in ['S3_MILESTONE pe_entry ','S3_MILESTONE winmain ','S3_COUNTER instructions=']:
            if not any(line.startswith(marker) for line in result['milestones']):
                raise ValueError('missing offline milestone '+marker)
        if any(line.startswith('S3_STOP ') or
               line.startswith('S3_COUNTER ') and not line.endswith(' fallback=0')
               for line in result['milestones']):
            raise ValueError('unexpected guest stop or fallback')
