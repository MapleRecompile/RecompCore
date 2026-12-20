"""Round-trip BF2 root snapshots without touching a checkout's diagnostic saves."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import os

ROOT=Path(__file__).resolve().parents[1]
PREVIOUS='fbd32970985bee14d7139bf4109492eea6caf85d'


def prepare(project,tree,previous=False):
    tree.mkdir()
    if previous:
        archive=subprocess.check_output(['git','archive',PREVIOUS,'web','tools/assets.mjs','tools/probe.mjs'],cwd=project)
        subprocess.run(['tar','-xf','-'],input=archive,cwd=tree,check=True)
    else:
        shutil.copytree(project/'web',tree/'web')
        (tree/'tools').mkdir()
        for name in ('assets.mjs','probe.mjs'):
            shutil.copyfile(project/'tools'/name,tree/'tools'/name)
    (tree/'build').mkdir()
    (tree/'build/web').symlink_to(project/'build/web')
    boot=tree/'web/boot.mjs'
    text=boot.read_text()
    # Hash VM state locally. Only return diagnostics to the controlling test.
    marker='    return {receive,resume,execute,records,calls,'
    if text.count(marker)!=1:
        raise ValueError('unexpected BF2 VM interface')
    text=text.replace(marker,'    return {pool,guest,importsMap:imports,cpuBytes,r,'+marker.split('{')[1])
    resume="        return execute('BF2.exe',true)"
    if text.count(resume)!=1:
        raise ValueError('unexpected checkpoint continuation')
    text=text.replace(resume,"""        for(const [ptr,n] of state.collections.live){
            if(pool.live.get(ptr)!==n)throw Error('live allocation mismatch')
        }
        for(const [n,items] of state.collections.bins){
            if(JSON.stringify(pool.bins.get(n))!==JSON.stringify(items))throw Error('heap bin mismatch')
        }
        if(state.root){
            for(const [sym,pc] of state.root.dynamicExports){
                if(symbols.get('psapi.dll!'+sym)!==pc)throw Error('restored symbol mismatch')
            }
        }
"""+resume)
    boot.write_text(text)
    probe=tree/'tools/probe.mjs'
    text=probe.read_text().replace('const vm=await load','let snapshot\nconst vm=await load')
    text=text.replace('save:state=>writeFileSync(checkpoint,serialize(state))',
                      'save:state=>{snapshot=state;writeFileSync(checkpoint,serialize(state))}')
    text=text.replace('await vm.resume(deserialize(await readFile(checkpoint)))',
                      'await vm.resume(snapshot=deserialize(await readFile(checkpoint)))')
    probe.write_text(text[:text.index('console.log(JSON.stringify(')]+"""
if(!snapshot)throw Error('root not reached')
const pool=vm.pool,retired=pool.retired??new Map()
const digest=createHash('sha256')
const blocks=[...(snapshot.collections.retired??[])].sort(([a],[b])=>a-b)
for(const [addr,size] of blocks){
    if(pool.live.get(addr)||retired.get(addr)!==size)throw Error('callback storage mismatch')
    digest.update(vm.guest.subarray(addr,addr+size))
}
const hash=data=>createHash('sha256').update(data).digest('hex')
const cpu=vm.cpuBytes.slice(),offset=vm.r.byteOffset-vm.cpuBytes.byteOffset+32
if(new DataView(cpu.buffer).getUint32(offset,true)!==vm.r[8])throw Error('unexpected EIP field')
cpu.fill(0,offset,offset+4)
console.log(JSON.stringify({calls:vm.calls,records:vm.records,heap:pool.top,exceptPC:hash(cpu),
    cpu:hash(vm.cpuBytes),imports:hash(JSON.stringify([...vm.importsMap])),
    dynamic:snapshot.root?.dynamicExports.length??0,
    entries:retired.size,blocks:blocks.length,bytes:digest.digest('hex'),build:loadedBuild}))
""")


def probe(tree,mode):
    raw=subprocess.check_output(['node','--import',ROOT/'tests/fixed_clock.mjs','tools/probe.mjs',
                                 'msvcp71.dll','Memory.dll','dice_py.dll','BF2.exe'],cwd=tree,timeout=180,
                                env=dict(os.environ,BF2_TRACE='',BF2_D3DX='1',BF2_CHECKPOINT=mode))
    result=json.loads(raw)
    reasons=[r['reason'] for r in result['records']]
    if reasons!=['returned']*3+['CreateDevice requires WebGPU']:
        raise ValueError(('unexpected checkpoint route',reasons))
    return result


def check(project):
    with tempfile.TemporaryDirectory(prefix='bf2-checkpoint-') as private:
        current=Path(private)/'current'
        old=Path(private)/'previous'
        prepare(project,current)
        prepare(project,old,True)
        for origin in (current,old):
            before=probe(origin,'save')
            path=current/'build/fx-root.v8'
            if origin!=current:
                (origin/'build/fx-root.v8').replace(path)
            after=probe(current,'resume')
            path.unlink()
            if (origin==current)!=(before['blocks']>0):
                raise ValueError('unexpected checkpoint format')
            if origin==current:
                if before['dynamic']!=2 or before['blocks']!=621 or before!=after:
                    raise ValueError(('current snapshot mismatch',[k for k in before if before[k]!=after[k]]))
                print('current snapshot matched',before['blocks'],'retired blocks',flush=True)
            else:
                # Legacy saves omitted PSAPI bindings. Two addresses are absent
                # before graphics binds its methods. Compare every other CPU byte.
                a,b=before['records'][-1],after['records'][-1]
                if int(a['regs'][8],16)-int(b['regs'][8],16)!=32:
                    raise ValueError('unexpected legacy import displacement')
                if b['moduleEvents'] or b['profileAccess'] or not 0<b['steps']<a['steps']:
                    raise ValueError('unexpected legacy diagnostics')
                if {k for k in before if before[k]!=after[k]}!={'cpu','imports','records'}:
                    raise ValueError('unexpected legacy state difference')
                if (before['records'][:-1]!=after['records'][:-1] or a['regs'][:8]!=b['regs'][:8]
                        or {k for k in a if a[k]!=b[k]}!={'regs','moduleEvents','profileAccess','steps'}):
                    raise ValueError('unexpected legacy record difference')
                print('legacy snapshot reached expected stop with known EIP and diagnostic differences')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    check(parser.parse_args().project.resolve())
