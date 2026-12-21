"""Check browser returns and isolated Wasm dispatch probes against the x86 registry."""
import csv
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from recompcore.registry import Contract
from tools.game_calls import compare_rounds,validate_route_checks


def wasm_pops(project,sha):
    wasm=project/'build/web/bf2fx.wasm'
    with wasm.open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=sha:
            raise ValueError('different Wasm for import return probes')
    source=(project/'tests/fast_imports.mjs').read_text()
    for anchor,guard in [('assert.equal(regs[4],sp+(ok?pop:0))','if(ok)'),
                         ('assert.equal(regs[8],0xfdfff00)','')]:
        if source.count(anchor)!=1:raise ValueError('changed Wasm probe '+anchor)
        source=source.replace(anchor,anchor+';'+guard+' observe(kind,regs[4]-sp-4)')
    source="""const deltas={}
function observe(kind,bytes){
    if(kind in deltas)assert.equal(deltas[kind],bytes)
    deltas[kind]=bytes
}
"""+source+'\nconsole.log(JSON.stringify(deltas))\n'
    with tempfile.TemporaryDirectory(prefix='core-abi-') as folder:
        script=Path(folder)/'probe.mjs'
        script.write_text(source)
        output=subprocess.check_output(['node',script,wasm],text=True)
    with wasm.open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=sha:
            raise ValueError('changed Wasm during probe')
    return {int(k):v for k,v in json.loads(output).items()}


def check_sample(sample,total,contract,pops):
    def check_delta(n):
        if type(n) is not int or n<0:raise ValueError('invalid pop')
        contract.check(0,4+n)
    def count(n):
        if type(n) is not int or n<0:raise ValueError('invalid return count')
        return n
    def histogram(deltas):
        if not isinstance(deltas,dict):raise ValueError('invalid stack histogram')
        for delta,n in deltas.items():
            if not delta.isdecimal() or not count(n):raise ValueError('invalid stack delta')
            check_delta(int(delta))
        return sum(deltas.values())
    direct=histogram(sample['pops'])
    resumed=histogram(sample['resumed'])
    fast=count(sample['fast'])
    fields={'pops','resumed','fast','redirected'}
    if fast:
        fields.add('kind')
        kind=sample['kind']
        if type(kind) is not int or kind not in pops:raise ValueError('untested Wasm binding')
        check_delta(pops[kind])
    if (sample.keys()!=fields or count(sample['redirected'])!=resumed
            or not count(total) or direct+resumed+fast!=total):
        raise ValueError('incomplete return accounting')
    return direct,resumed,fast


def check_join_input(data):
    from tools.input_evidence import join_translation
    if data.get('join_frames')!=2 or data.get('sync_input') is not True or set(data.get('input',{}))!={'cold','warm'}:
        raise ValueError('missing synchronized join')
    for mode,sample in data['input'].items():
        check=join_translation(sample,data['calls'][mode])
        if check['up']-check['down']!=2 or not check['held'] or not check['translated']:
            raise ValueError('missing held Escape translation '+mode)


def single_frame(rows,reference,default,project):
    # Additional run only. Never substitute this subset for the full ABI check.
    from io import StringIO
    from tools.input_evidence import IMPORTS
    keys={(dll.lower(),api) for api,(dll,_) in IMPORTS.items() if api!='sqrt'}
    expected={dll+'!'+api for api,(dll,_) in IMPORTS.items() if api!='sqrt'}
    for mode in ('cold','warm'):
        if expected.intersection(default['calls'][mode]) or len(default['calls'][mode])!=430:
            raise ValueError('unexpected default key coverage')
    subset=[r for r in rows if (r['dll'],r['api']) not in keys]
    return_matrix(subset,reference,default,project,StringIO())


def return_matrix(rows,reference,data,project,out):
    if any(k in data for k in ('join_frames','sync_input','input')):
        check_join_input(data)
    compare_rounds(reference,data)
    validate_route_checks(data['routeChecks'])
    pops=wasm_pops(project,data['wasm'])
    index={(r['dll'],r['api']):r for r in rows if r['project']=='ReBF2'
           and any(k.startswith('oman-') for k in r['calls'])}
    if set(data['stacks'])!={'cold','warm'}:raise ValueError('missing Oman sessions')
    sessions={}
    kinds={}
    for mode,stacks in data['stacks'].items():
        calls=data['calls'][mode]
        if stacks.keys()!=calls.keys():raise ValueError('incomplete Oman stack table')
        session=sessions[mode]={}
        for name,sample in stacks.items():
            dll,api=name.split('!',1)
            key=dll.lower(),'#'+api if api.isdecimal() else api
            if key not in index or key in session:raise ValueError('unknown or duplicate return '+name)
            kind=sample.get('kind')
            if kinds.setdefault(key,kind)!=kind:
                raise ValueError('changed Wasm binding '+name)
            row=index[key]
            contract=Contract(row['convention'],row['words'],name)
            try:
                session[key]=check_sample(sample,calls[name],contract,pops)
            except ValueError as exc:
                raise ValueError((mode,name,str(exc))) from exc
    if set.union(*(set(v) for v in sessions.values()))!=index.keys():
        raise ValueError('missing Oman interfaces')
    writer=csv.writer(out,lineterminator='\n')
    writer.writerow(['dll','api','convention','stack_words','wasm_kind']+
                    [mode+'_'+field for mode in ('cold','warm') for field in ('direct','resumed','wasm')])
    for key,row in sorted(index.items()):
        writer.writerow([*key,row['convention'],row['words'],kinds[key]]+
                        [n for mode in ('cold','warm') for n in sessions[mode].get(key,(0,0,0))])
