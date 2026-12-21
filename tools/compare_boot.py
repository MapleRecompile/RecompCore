"""Compare ReBF2 startup against a local Git revision with one linked Wasm and fixed clocks."""
import argparse
import re
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import shutil
import sys
from collections import Counter

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('bf',type=Path)
parser.add_argument('revision')
parser.add_argument('output',type=Path)
parser.add_argument('--audit',action='store_true')
parser.add_argument('--directory-delta',action='store_true',
                    help='diagnose legacy CreateDirectoryW changes in a separate three-way run')
parser.add_argument('--parameters-delta',action='store_true',help='test virtual desktop settings in a private copy')
args = parser.parse_args()
if args.parameters_delta:
    if args.audit or args.directory_delta:parser.error('use --parameters-delta separately')
    import parameters_audit
    args.audit=True
if args.directory_delta:
    from directory_audit import REFERENCE,compare,instrument,restore_resolver
    if args.audit:parser.error('use --audit separately for strict equality')
    args.audit=True
bf = args.bf.resolve()
revision = subprocess.check_output(['git','rev-parse','--verify','--end-of-options',
                                    args.revision+'^{commit}'],cwd=bf,text=True).strip()


def wasm_digest():
    with (bf/'build/web/bf2fx.wasm').open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def probe(tree):
    import os
    if args.audit:
        boot=tree/'web/boot.mjs'
        source=boot.read_text()
        marker='    function hostSlow(dll,s,key,sp,ret,a,b,c,d){'
        if source.count(marker)!=1:
            raise ValueError('unexpected import dispatcher')
        sys.path.insert(0,str(root))
        from recompcore.registry import bf_contracts
        contracts=bf_contracts()
        pop={dll+'!'+name:0 if c.convention in ('cdecl','x87') else c.words
             for (dll,name),c in contracts.items() if c.convention in ('cdecl','x87') or c.words is not None}
        words={dll+'!'+name:c.words for (dll,name),c in contracts.items()}
        hook='        const {dll,s,key}=bound'
        if source.count(hook)!=1:
            raise ValueError('unexpected host binding')
        stack=(root/'tests/stack_audit.js').read_text().replace('__CORE_POP_TABLE__',json.dumps(pop))
        stack=stack.replace('__CORE_WORD_TABLE__',json.dumps(words))
        attach='r[0]=base;r[4]=sp+cleanup;r[8]=ret'
        host='    function host(){'
        # Avoid the guest deleting destructors at 0xfff0020 through 0xfff0070.
        resume_pc='0xfff00f0'
        stack=stack.replace('__CORE_RESUME_PC__',resume_pc)
        if source.count(attach)!=1 or source.count(host)!=1 or resume_pc in source.lower():
            raise ValueError('unexpected continuation boundary')
        source=source.replace(hook,stack+hook).replace(attach,attach+';checkedResume(false)')
        source=source.replace(host,host+f'\n        if(r[8]==={resume_pc})return checkedResume(true)')
        audit=(root/'tests/import_audit.js').read_text()
        if args.directory_delta:audit=instrument(audit)
        if args.parameters_delta:audit=parameters_audit.instrument(audit)
        boot.write_text("import {createHash} from 'node:crypto'\nglobalThis.resumed={};globalThis.checked={};globalThis.deferred={};globalThis.audit=[]\n"+
                        source.replace(marker,audit+marker))
        tool=tree/'tools/probe.mjs'
        tool.write_text(tool.read_text().replace('JSON.stringify({','JSON.stringify({resumed:globalThis.resumed,checked:globalThis.checked,deferred:globalThis.deferred,audit:globalThis.audit,'))
    raw = subprocess.check_output(['node','--import',root/'tests/fixed_clock.mjs','tools/probe.mjs',
                                   'msvcp71.dll','Memory.dll','dice_py.dll','BF2.exe'],
                                  env=dict(os.environ,BF2_D3DX='1',BF2_TRACE='',BF2_CHECKPOINT='',BF2_RESOLUTIONS='1'),
                                  cwd=tree,timeout=180)
    data = json.loads(raw)
    if [r['reason'] for r in data['records']] != ['returned']*3+['CreateDevice requires WebGPU']:
        raise ValueError('unexpected stop')
    if args.audit and data['resumed']!=data['deferred']:
        raise ValueError('incomplete callback returns')
    return data


with tempfile.TemporaryDirectory() as tmp:
    old = Path(tmp)
    archive = subprocess.check_output(['git','archive',revision,'web','tools/assets.mjs','tools/probe.mjs'],cwd=bf)
    subprocess.run(['tar','-xf','-'],input=archive,cwd=old,check=True)
    (old/'build').mkdir()
    (old/'build/web').symlink_to(bf/'build/web')
    current=old/'current'
    if args.audit:
        shutil.copytree(bf/'web',current/'web')
        (current/'tools').mkdir()
        for name in ('assets.mjs','probe.mjs'):
            shutil.copyfile(bf/'tools'/name,current/'tools'/name)
        (current/'build').symlink_to(old/'build')
    digest=wasm_digest()
    if args.directory_delta:
        if revision!=REFERENCE:raise ValueError('expected frozen directory reference')
        control=old/'control'
        shutil.copytree(current,control,symlinks=True)
        boot=control/'web/boot.mjs'
        boot.write_text(restore_resolver((old/'web/boot.mjs').read_text(),boot.read_text()))
    if args.parameters_delta:
        candidate=old/'parameters'
        shutil.copytree(current,candidate,symlinks=True)
        boot=candidate/'web/boot.mjs'
        boot.write_text(parameters_audit.stage(boot.read_text()))
    before,after = probe(old),probe(current if args.audit else bf)
    if args.parameters_delta:
        tested=probe(candidate)
        result=parameters_audit.compare(before['audit'],after['audit'],tested['audit'],digest)
        frozen=json.loads((root/'docs/baselines/bf-stack.json').read_text())
        parameters_audit.verify(result,frozen)
        if (digest!=wasm_digest() or frozen['wasm']!=digest or revision!=frozen['reference']
                or result['control']!=frozen['trace']):
            raise ValueError('different startup reference')
        args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
        print(result['total'],'calls,',result['changed'],'differences')
        sys.exit(0)
    if args.directory_delta:
        replay=probe(control)
        base=root/'docs/baselines'
        frozen=[json.loads((base/f'bf-stack{suffix}.json').read_text()) for suffix in ('-bf65766','')]
        if digest!=wasm_digest() or any(item['wasm']!=digest for item in frozen):
            raise ValueError('unexpected directory probe Wasm')
        result=compare(before['audit'],after['audit'],replay['audit'],*frozen)
        args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
        print(result['calls'],'calls,',len(result['differences']),'directory differences, zero with legacy resolver')
        sys.exit(0)
    if 'resolutions' not in before:
        # Older probes lack lookup evidence. Compare only common fields.
        baseline_view={k:v for k,v in after.items() if k!='resolutions'}
    else:
        baseline_view=after
    if args.audit:
        left,right=before.pop('audit'),after.pop('audit')
        if not left or left!=right:
            index=next((i for i,(a,b) in enumerate(zip(left,right)) if a!=b),min(len(left),len(right)))
            raise ValueError(('per-call comparison failed',index,[x[0] for x in left[index:index+1]],
                              [x[0] for x in right[index:index+1]]))
        if not after['checked']:
            raise ValueError('no stack evidence')
        counts=Counter(row[0] for row in right)
        if (counts!=Counter(after['checked'])+Counter(after['resumed']) or
                any(after['calls'].get(key)!=n for key,n in counts.items())):
            raise ValueError('incomplete per-call comparison')
        print(dict(counts))
        baseline_view.pop('audit',None)
    if wasm_digest()!=digest:
        raise ValueError('Wasm changed during comparison')
    # New probes attach diagnostics to the expected WebGPU stop. Validate
    # these separately when comparing with a revision predating the fields.
    stop=after['records'][-1]
    # tools/probe.mjs starts a fresh VM with the default CRT seed.
    if type(stop.get('seed')) is not int or stop['seed']!=1:
        raise ValueError('unexpected initial guest seed')
    if 'build' in stop or 'callers' in stop:
        callers=stop.get('callers')
        if stop.get('build')!=digest or not isinstance(callers,list) or len(callers)>16:
            raise ValueError('invalid stop evidence')
        previous=-1
        for index,address in callers:
            if (type(index) is not int or not previous<index<64 or
                    not re.fullmatch(r'0x[1-9a-f][0-9a-f]{0,7}',address)):
                raise ValueError('invalid stop stack')
            previous=index
    legacy=before['records'][-1]
    added={'seed'}-legacy.keys()
    if {'build','callers'}.isdisjoint(legacy):
        added.update(('build','callers'))
    common={k:v for k,v in stop.items() if k not in added}
    baseline_view=dict(baseline_view,records=[*after['records'][:-1],common])
    if before!=baseline_view:
        raise ValueError('probe reports differ')
    print(digest,len(after['calls']),sum(after['calls'].values()))
    if args.audit:
        trace=hashlib.sha256(json.dumps(right,separators=(',',':')).encode()).hexdigest()
        after.update(audited=dict(counts),wasm=digest,reference=revision,trace=trace)
    args.output.write_text(json.dumps(after))
