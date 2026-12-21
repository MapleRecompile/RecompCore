"""Offline JS host and Wasm A/B with a temporary profile and no game server."""
from pathlib import Path
from collections import Counter
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def clock_probe(glue,script,trace):
    # Only intercept the two Emscripten clock imports during guest execution.
    # The page, its watchdog, and the browser continue to use live time.
    for name,expr in [('date_now','Date.now()'),('get_now','performance.timeOrigin + performance.now()')]:
        marker=f'var _emscripten_{name} = () => {expr};'
        if glue.count(marker)!=1:
            raise ValueError('unknown Emscripten clock '+name)
        glue=glue.replace(marker,f'var _emscripten_{name} = () => globalThis.s11Clock ? globalThis.s11Clock("{name}",()=>{expr}) : {expr};')
    anchor='const exit=module.callMain('
    if script.count(anchor)!=1 or script.count('postMessage({exit,')!=1:
        raise ValueError('missing Worker clock boundary')
    hook="""const clock=[], replay=TRACE
            // The private peer fixture creates a real pthread. Host polling
            // while it starts cannot be driven by another run's wait count.
            let peerLive=false
            globalThis.s11Peer=begin=>{
                if(peerLive===begin)throw Error('bad peer clock boundary')
                peerLive=begin
                globalThis.s11Clock(begin?'peer_begin':'peer_end',()=>0)
            }
            globalThis.s11Clock=(kind,live)=>{
                if(peerLive && kind!=='peer_begin')return live()
                const at=clock.length
                if(at>=8192 || (replay && replay[at]?.[0]!==kind)){
                    const error='clock divergence '+at+' expected '+replay?.[at]?.[0]+' got '+kind
                    // A C++ abort may otherwise hide the first import error.
                    postMessage({error:error+' '+new Error().stack})
                    throw Error(error)
                }
                const value=replay ? replay[at][1] : live()
                if(!Number.isFinite(value)) throw Error('invalid clock value')
                clock.push([kind,value])
                return value
            }
            """.replace('TRACE',json.dumps(trace,allow_nan=False))
    return glue,script.replace(anchor,hook+anchor).replace('postMessage({exit,','postMessage({clock,exit,')


def launch(project,folder,binary,*,record=False,trace=None):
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
    worker=folder/'web/worker.js'
    script=worker.read_text().replace('        const print = line => {', '''        const counts=[],lookups=[],tls=[],waits=[],heaps=[],stacks=[]
        const print = line => {
            if(line==='S11_PEER begin'||line==='S11_PEER end'){
                globalThis.s11Peer(line==='S11_PEER begin')
                return
            }
            if(line.startsWith('S11_STACK ')){stacks.push(line);return}
            if(line.startsWith('S11_HEAP ')){heaps.push(line);return}
            if(line.startsWith('S11_WAIT ')){waits.push(line);return}
            if(line.startsWith('S11_TLS ')){tls.push(line);return}
            if(line.startsWith('S11_RESOLVE '))lookups.push(line)
            if(line.startsWith('S8_API ')||line.startsWith('S8_BOUNDARY '))counts.push(line)''')
    script=script.replace('postMessage({exit,milestones,','postMessage({exit,counts,lookups,tls,waits,heaps,stacks,milestones,')
    if record or trace is not None:
        glue,script=clock_probe(glue,script,trace)
    (dest/(name+'.js')).write_text(glue.replace('var ENV = {};','var ENV = {V083_TRACE_RESOLUTIONS:"1"};'))
    worker.write_text(script)
    server=tools/'s7/serve.mjs'
    server.write_text(server.read_text().replace('text.length>16384','text.length>2097152'))
    output=subprocess.run(['node',server,'--test'],cwd=folder,capture_output=True,text=True)
    if output.returncode:
        # The Worker error precedes a long startup log. Preserve that cause.
        for line in output.stdout.splitlines():
            if line.startswith('{"error"'):
                raise RuntimeError(json.loads(line)['error'][:1000])
        raise RuntimeError(output.stdout[-2600:]+output.stderr[-900:])
    reports=[json.loads(line) for line in output.stdout.splitlines() if line.startswith('{"passes":')]
    if len(reports)!=1:
        raise RuntimeError(output.stdout[-900:])
    guest,=reports[0]['passes']
    if guest['exit']!=0 or 'S6_MODAL connection_error' not in guest['milestones']:
        raise ValueError(guest['milestones'])
    if record and not guest.get('clock'):
        raise ValueError('no clock observations')
    if trace is not None and guest.get('clock')!=trace:
        raise ValueError('incomplete clock replay')
    if guest['sha']!=digest(binary/(name+'.wasm')):
        raise ValueError('unexpected Wasm')
    print('offline',guest['sha'],guest['milestones'],len(guest['counts']),len(guest['lookups']),flush=True)
    return guest


def replay_worker(project,folder,binary,trace,*,stack,retry_clock=False):
    # A browser worker may perform an extra time read while polling. Restart
    # only on a clock-kind mismatch, with the entire original trace unchanged.
    attempts=3 if (stack or retry_clock) and trace else 1
    for attempt in range(attempts):
        target=folder if not attempt else folder.with_name(f'{folder.name}-{attempt}')
        try:
            return launch(project,target,binary,trace=trace)
        except RuntimeError as error:
            mismatch=re.match(r'(?:Error: )?clock divergence [0-9]+ expected (?:date_now|get_now) got (?:date_now|get_now)\b',str(error))
            if not mismatch or attempt+1==attempts:
                raise
            print(target.name,mismatch.group(),'restarting Worker',flush=True)


def compare(project,build,objects,events=None,*,reference_dir=None,corrected_tls=None,replay_clock=False,tls_calls=False,paired_inputs=False,wait_calls=False,resume=False,peer=False,heap=False,stack=False):
    base=project/'build/wasm'
    commands=subprocess.check_output(['ninja','-t','commands','v083-startup'],cwd=base,text=True)
    line,=[x for x in commands.splitlines() if ' -o bin/v083-startup.js ' in x]
    args=shlex.split(line.split(' && ')[1])
    if Path(args[0]).name!='em++':
        raise ValueError('unexpected linker')
    args[args.index('-o')+1]=str(build/'v083-startup.js')
    for obj in objects:
        previous=obj
        if obj not in args and obj.endswith('/generated/s4_waveout.cpp.o'):
            previous='kit-dx/CMakeFiles/recomp_dx.dir/waveout.cpp.o'
        if obj not in args and obj.endswith(('/generated/crt_stdio.cpp.o','/generated/crt_cpp.cpp.o','/generated/kernel32_wide.cpp.o')):
            previous=obj.replace('/__/generated/','/')
        if args.count(previous)!=1:
            raise ValueError('unexpected base object '+previous)
        args[args.index(previous)]=str(build/obj)
    def inputs():
        return [digest(base/item) for item in args if item.endswith(('.o','.a'))]
    before=inputs()
    subprocess.run(args,cwd=base,check=True,env=dict(os.environ,BINARYEN_CORES='1'))
    if before!=inputs():
        raise ValueError('objects changed during relink')
    reference=build/'reference'
    reference.mkdir()
    legacy=args.copy()
    references=([reference_dir/obj for obj in objects] if reference_dir else [base/objects[0]])
    for obj,path in zip(objects,references):
        legacy[legacy.index(str(build/obj))]=str(path)
    legacy[legacy.index('-o')+1]=str(reference/'v083-startup.js')
    baseline_objects=[digest(path) for path in references]
    subprocess.run(legacy,cwd=base,check=True,env=dict(os.environ,BINARYEN_CORES='1'))
    if before!=inputs() or baseline_objects!=[digest(path) for path in references]:
        raise ValueError('objects changed during reference link')
    if corrected_tls:
        if not (tls_calls and replay_clock and reference_dir):
            raise ValueError('TLS policy comparison requires a traced control')
        fixed=build/'corrected'
        fixed.mkdir()
        patch=legacy.copy()
        patch[patch.index(str(references[0]))]=str(corrected_tls)
        patch[patch.index('-o')+1]=str(fixed/'v083-startup.js')
        correction=digest(corrected_tls)
        subprocess.run(patch,cwd=base,check=True,env=dict(os.environ,BINARYEN_CORES='1'))
        if before!=inputs() or baseline_objects!=[digest(path) for path in references] or digest(corrected_tls)!=correction:
            raise ValueError('objects changed during corrected link')
    old=launch(project,build/'old',reference,record=replay_clock)
    trace=old.get('clock')
    if peer and [kind for kind,_ in trace if kind.startswith('peer_')]!=['peer_begin','peer_end']:
        raise ValueError('missing peer clock boundary')
    if replay_clock:
        print('clock inputs',Counter(name for name,_ in trace),flush=True)
    new=replay_worker(project,build/'new',build,trace,stack=stack,retry_clock=bool(corrected_tls))
    if tls_calls:
        from tls_trace import audit_shadow
        audit_shadow(new)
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
    errors=[]
    def call_differences(label,other):
        if heap:
            from maple_heap import compare_heap
            try:
                compare_heap(old,other)
            except ValueError as error:
                errors.append((label,error.args))
                print(label,error,flush=True)
        if tls_calls:
            from tls_trace import compare_tls
            try:
                compare_tls(old,other,paired_inputs=paired_inputs or bool(corrected_tls))
            except ValueError as error:
                errors.append((label,error.args))
                print(label,error,flush=True)
    changed=differences(old,new)
    if corrected_tls:
        from tls_trace import compare_tls,compare_policy
        corrected=replay_worker(project,build/'fixed',fixed,trace,stack=False,retry_clock=True)
        if differences(old,corrected):raise ValueError('TLS correction changed control flow')
        compare_tls(corrected,new,paired_inputs=True)
        compare_policy(old,corrected)
    else:
        call_differences('candidate',new)
    if events:
        Path(events).write_text('\n'.join(new['lookups']+new['counts'])+'\n')
    repeated=False
    if changed or replay_clock or wait_calls:
        repeat=replay_worker(project,build/'repeat',reference,trace,stack=stack,retry_clock=bool(corrected_tls))
        repeated=differences(old,repeat)
        call_differences('control replay',repeat)
        if wait_calls:
            from wait_trace import compare_wait_replay
            compare_wait_replay(old,new,repeat)
            if peer:
                from wait_trace import verify_peer
                for guest in (old,new,repeat):
                    verify_peer(guest)
            if resume:
                from wait_trace import verify
                for guest in (old,new,repeat):
                    returned=[op for op,phase,_ in verify(guest) if phase=='out' and op.startswith('Wait')]
                    if returned!=['WaitForSingleObject','WaitForMultipleObjects',
                                  'WaitForMultipleObjects','WaitForSingleObject']:
                        raise ValueError(('missing resumed waits',returned))
    if errors:
        raise ValueError(errors)
    if changed or repeated:
        raise ValueError('offline traces differ')
    if stack:
        return dict(clock=trace,stacks=new['stacks'],counts=new['counts'],reference=old['sha'],wasm=new['sha'])


def audio_route(project,build):
    import sys
    sys.path[:0]=[str(project/'tools/s6'),str(Path(__file__).resolve().parents[1])]
    from core_scene import run,ROUTES
    from recompcore.candidate import replay_frames
    for folder in (build/'reference',build):
        sha=digest(folder/'v083-startup.wasm')
        rows=run(folder,'audio',0,sha)
        frames=replay_frames(rows,'audio',0,sha,'v083-startup.wasm',ROUTES['audio'])
        print('audio',sha,len(frames),sum(f.get('sound',False) for f in frames),flush=True)


def profile_compare(project,build,stepped=False,replay_clock=False,calendar=False,readonly_files=False,exit_table=False):
    # Recompile the gated units for both configurations.
    # Neither side writes to Ninja's build or dependency database.
    base=project/'build/wasm'
    commands=subprocess.check_output(['ninja','-t','commands','v083-startup'],cwd=base,text=True)
    objects=[]
    sources=['backends/audio/miles.cpp','runtime/startup.cpp']
    if calendar or readonly_files or exit_table:
        sources.append('runtime/nls.cpp')
    for source in sources:
        line,=[line for line in commands.splitlines() if line.endswith(' -c '+str(project/source))]
        args=shlex.split(line)
        if Path(args[0]).name!='em++' or args[-2]!='-c':
            raise ValueError('unexpected compilation rule')
        obj=Path(args[args.index('-o')+1])
        if obj.is_absolute() or '..' in obj.parts or obj.suffix!='.o':
            raise ValueError('unexpected compilation output')
        if stepped and source=='runtime/startup.cpp':
            text=(project/source).read_text()
            hook='int main(int argc, char **argv)\n{'
            if text.count(hook)!=1:
                raise ValueError('unknown startup entry')
            clock='\n    host_set_time_source([]() -> uint32_t { static std::atomic<uint32_t> ms{1000}; return ms.fetch_add(1); });'
            copy=build/'startup.cpp'
            copy.write_text(text.replace(hook,hook+clock))
            args[-1]=str(copy)
            args[1:1]=['-iquote',str(project/'runtime'),'-include','atomic']
        for enabled,folder in [(0,build/'control'),(1,build)]:
            (folder/obj).parent.mkdir(parents=True,exist_ok=True)
            # A configured build may already enable the device adapters.
            command=[flag for flag in args if flag not in ('-DV083_CORE_WINMM=1','-DV083_CORE_WINMM=0')]
            for flag,suffix in [('-MT',''),('-MF','.d'),('-o','')]:
                i=command.index(flag)+1
                if command[i]!=str(obj)+suffix:
                    raise ValueError('unexpected dependency output')
                command[i]=str(folder/obj)+suffix
            if calendar or readonly_files or exit_table:
                command[1:1]=['-UV083_CORE_WINMM','-DV083_CORE_WINMM=1','-UV083_LEGACY_DATE']
                command.insert(4,'-UV083_LEGACY_READONLY_FILES')
                if exit_table and source=='runtime/startup.cpp':
                    text=(project/source).read_text()
                    if not enabled:
                        revision='206ae28b05cba000a7c44b15efcea4d9bb51d027'
                        old=subprocess.check_output(['git','show',revision+':'+source],cwd=project,text=True)
                        def handler(code):
                            start=code.index('static void register_dll_exit_callback(')
                            return code[start:code.index('\n}',start)+2]
                        if handler(text)==handler(old):
                            raise ValueError('unchanged exit table handler')
                        text=text.replace(handler(text),handler(old))
                    copy=folder/'startup.cpp'
                    copy.write_text(text)
                    command[-1]=str(copy)
                    command[1:1]=['-iquote',str(project/'runtime')]
                if not enabled and not exit_table:
                    command.insert(5,'-DV083_LEGACY_READONLY_FILES=1' if readonly_files else '-DV083_LEGACY_DATE=1')
            else:
                command[1:1]=['-UV083_CORE_WINMM',f'-DV083_CORE_WINMM={enabled}']
            subprocess.run(command,cwd=base,check=True,env=dict(os.environ,TMPDIR=str(build),
                           EMCC_CORES='1',BINARYEN_CORES='1'))
        objects.append(str(obj))
    compare(project,build,objects,reference_dir=build/'control',replay_clock=replay_clock)


if __name__=='__main__':
    import argparse
    import tempfile
    parser=argparse.ArgumentParser(description='Verify an isolated ReMaple Worker boot and loaded Wasm digest.')
    parser.add_argument('project',type=Path)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--winmm',action='store_true',help='compare offline startup after an isolated media relink')
    group.add_argument('--exit-table',action='store_true',help='compare old and current DLL exit table handlers under clock replay')
    group.add_argument('--readonly-files',action='store_true',help='compare offline startup with and without read-only file handlers')
    group.add_argument('--calendar',action='store_true',help='compare legacy and active date/time shims with WinMM enabled and clock replay')
    group.add_argument('--binary',type=Path,help='directory with the paired startup JS and Wasm')
    parser.add_argument('--audio',action='store_true',help='follow offline parity with cold and warm private audio routes')
    clocks=parser.add_mutually_exclusive_group()
    clocks.add_argument('--replay-clock',action='store_true',help='replay the control Worker clock inputs on both builds')
    clocks.add_argument('--stepped',action='store_true',help='advance guest milliseconds per clock read in both temporary WinMM builds')
    args=parser.parse_args()
    if (args.stepped or args.replay_clock) and not args.winmm:parser.error('clock controls require --winmm')
    if args.audio and not args.replay_clock:parser.error('--audio requires --winmm --replay-clock')
    project=args.project.resolve()
    binary=(args.binary or project/'build/wasm/bin').resolve()
    with tempfile.TemporaryDirectory(prefix='core-maple-diagnostic-') as private:
        if args.winmm or args.calendar or args.readonly_files or args.exit_table:
            profile_compare(project,Path(private),args.stepped,args.replay_clock or args.calendar or args.readonly_files or args.exit_table,
                            args.calendar,args.readonly_files,args.exit_table)
            if args.audio:audio_route(project,Path(private))
            raise SystemExit(0)
        result=launch(project,Path(private)/'client',binary)
        for marker in ['S3_MILESTONE pe_entry ','S3_MILESTONE winmain ','S3_COUNTER instructions=']:
            if not any(line.startswith(marker) for line in result['milestones']):
                raise ValueError('missing offline milestone '+marker)
        if any(line.startswith('S3_STOP ') or
               line.startswith('S3_COUNTER ') and not line.endswith(' fallback=0')
               for line in result['milestones']):
            raise ValueError('unexpected guest stop or fallback')
