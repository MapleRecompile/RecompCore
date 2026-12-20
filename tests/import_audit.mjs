import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'

const source=readFileSync(new URL('import_audit.js',import.meta.url),'utf8')
const start=Function('createHash','globalThis','cpuBytes','guest','get','r','threads','teb','handles',
    source+'\nreturn auditStart')

function sample(name,change=()=>{}){
    const guest=new Uint8Array(4096),cpuBytes=new Uint8Array(128),r=new Uint32Array(cpuBytes.buffer,0,9)
    const view=new DataView(guest.buffer),put=(p,v)=>view.setUint32(p,v,true)
    const handles=new Map([[7,{pos:42,f:{size:128}}]])
    const threads={id:1,blocked:false},report={audit:[]}
    const sp=2048
    ;[0x1234,7,512,64,768,0].forEach((n,i)=>put(sp+i*4,n))
    put(768,3)
    r[4]=sp
    const fn=start(createHash,report,cpuBytes,guest,p=>view.getUint32(p,true),r,threads,0,handles)
    const finish=fn('sample.dll!'+name,sp,5)
    r[0]=1
    change({guest,r,handles,threads,put,cpuBytes})
    finish()
    assert.equal(report.audit.length,1)
    assert.match(report.audit[0][1],/^[a-f0-9]{64}$/)
    return report.audit[0][1]
}
const reference=sample('ReadFile')
for(const mutate of [
    ({guest})=>guest[514]++,
    ({r})=>r[0]=0,
    ({r})=>r[7]++,
    ({cpuBytes})=>cpuBytes[90]++,
    ({handles})=>handles.get(7).pos++,
    ({threads})=>threads.id++,
    ({threads})=>threads.blocked=true,
    ({put})=>put(52,5),
    ({put})=>put(0x400,1)
])assert.notEqual(sample('ReadFile',mutate),reference)
assert.equal(sample('ReadFile',({guest})=>guest[515]++),reference)
assert.throws(()=>sample('ReadFile',({put})=>put(768,4096)),/invalid output/)
assert.notEqual(sample('fseek'),sample('fseek',({handles})=>handles.get(7).eof=true))
