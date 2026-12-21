"""Record ReBF2 browser import stack deltas without changing the installed runtime."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from recompcore.candidate import replay_frames
from tools.game_calls import events,round_differences


def instrument(web):
    def patch(file,marker,replacement):
        path=web/file
        src=path.read_text()
        if src.count(marker)!=1:raise ValueError('unexpected dispatch site '+marker)
        path.write_text(src.replace(marker,replacement))
    if '0xfff00f0' in (web/'boot.mjs').read_text().lower():
        raise ValueError('occupied initializer return')
    patch('boot.mjs','    function host(){','    function host(){\n        if(r[8]===0xfff00f0)return resumeStack(true)')
    for site in ['r.set(saved);done(hr);return','r[0]=base;r[4]=sp+cleanup;r[8]=ret']:
        patch('boot.mjs',site,site.removesuffix(';return')+';resumeStack(false);return')
    patch('boot.mjs','fastCounters.push([key,counter])','fastCounters.push([key,counter,kind])')
    patch('boot.mjs','[key,counter] of fastCounters','[key,counter,kind] of fastCounters')
    dispatch='        const {dll,s,key}=bound\n        const sp=r[4],ret=get(sp)'
    patch('boot.mjs',dispatch,(ROOT/'tests/oman_stack.js').read_text()+dispatch)
    marker='            if(counter[0])calls[key]=(calls[key]||0)+counter[0]'
    patch('boot.mjs',marker,marker+'''
            if(counter[0]){
                const audit=stackSample(key)
                if(audit.kind&&audit.kind!==kind)throw Error('changed binding '+key)
                audit.kind=kind
                audit.fast+=counter[0]
            }''')
    patch('boot.mjs','return {receive,resume,execute,records,calls,','return {receive,resume,execute,records,calls,returnAudit,')
    patch('worker.mjs','calls:vm.calls,','calls:{...vm.calls,__stack:vm.returnAudit},')


def capture(bf,parameters=False,two_frame_join=False):
    sys.path.insert(0,str(bf/'tools'))
    import core_scene as runner
    web=bf/'build/web'
    sha=runner.digest(web/'bf2fx.wasm')
    calls={}
    observations={}
    def observe(mode,trace,keyboard):
        observations[mode]=dict(trace=trace,keyboard=keyboard)
    options=dict(core_parameters=True) if parameters else {}
    if two_frame_join:
        options.update(sync_input=True,join_frames=2,observe_input=observe)
    with tempfile.TemporaryDirectory(prefix='core-oman-stack-') as folder:
        stage=Path(folder)
        (stage/'tools').symlink_to(bf/'tools')
        shutil.copytree(bf/'web',stage/'web')
        if parameters:
            from tools.sync_web import render
            if (stage/'web/boot.mjs').read_text().count(render('system_parameters'))!=1:
                raise ValueError('stale system parameters module')
            boot=stage/'web/boot.mjs'
            code=boot.read_text()
            route=('if(options.coreSystemParameters===true)value=parameters.invoke(a,b,c,d)\n'
                   '            else kernelState.setLastError(50)')
            if code.count(route)!=1:raise ValueError('missing desktop option')
            boot.write_text(code.replace(route,route+"\n            if(value!==1)throw Error('desktop action failed '+a)"))
        instrument(stage/'web')
        original=runner.ROOT
        try:
            runner.ROOT=stage
            rows=runner.run(web,'return-menu',1,sha,observe_calls=calls.update,**options)
        finally:
            runner.ROOT=original
    replay_frames(rows,'return-menu',1,sha,'web/bf2fx.wasm',runner.ROUTES['return-menu'])
    if runner.digest(web/'bf2fx.wasm')!=sha:raise ValueError('changed browser Wasm')
    data=dict(scene='return-menu',wasm=sha,calls=calls,
              stacks={k:v.pop('__stack') for k,v in calls.items()},
              frames={r['mode']+'/'+r['state']:r['hash'] for r in rows},
              routeChecks={r['mode']:r['routeChecks'] for r in rows if r['state']=='returned'})
    if two_frame_join:
        from tools.input_evidence import join_translation
        for mode in ('cold','warm'):
            check=join_translation(observations[mode],calls[mode])
            print(mode,check)
        data.update(input=observations,join_frames=2,sync_input=True)
    list(events(data))
    for mode,diff in round_differences(json.loads((ROOT/'docs/baselines/bf-oman-api.json').read_text()),data).items():
        print(mode,'missing',diff['missing'],'added',diff['added'])
    return data


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--parameters',action='store_true')
    parser.add_argument('--two-frame-join',action='store_true',help='record synchronized two-frame Escape in the private browser controller')
    args=parser.parse_args()
    if args.output.exists():parser.error('output already exists')
    data=capture(args.project.resolve(),args.parameters,args.two_frame_join)
    with args.output.open('x') as out:
        json.dump(data,out,sort_keys=True,indent=2)
        out.write('\n')
