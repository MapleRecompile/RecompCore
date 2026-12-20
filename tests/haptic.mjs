import assert from 'node:assert/strict'
import {coreHaptic} from '../web/haptic.mjs'

for(const Memory of [ArrayBuffer,SharedArrayBuffer]){
    const buf=new Memory(1024),guest=new Uint8Array(buf),view=new DataView(buf)
    const obj=32,sp=512,key=768,out=900
    function run(sig,field,args){
        guest.set(Buffer.from(field+'\0'),key)
        ;[key,...args].forEach((n,i)=>view.setUint32(sp+4+i*4,n,true))
        return coreHaptic(view,'?SetVar@ControlBoxEffectParams@NovintHFX@@UAE_NPBD'+sig+'@Z',obj,sp)
    }
    assert.equal(run('Q','unknown',[out]),undefined)
    assert.equal(coreHaptic(view,'?Other',obj,sp),undefined)
    guest.fill(0xaa,obj,obj+288)
    const saved=guest.slice(obj,obj+288)
    assert.deepEqual(run('HN','pos_min',[-1,0,0]),{n:4,value:0})
    assert.deepEqual(run('HN','Output',[6,0,0]),{n:4,value:0})
    assert.deepEqual(run('H_N','constructor',[1,1]),{n:3,value:0})
    assert.deepEqual(guest.slice(obj,obj+288),saved)
    assert.deepEqual(run('_N','manualStart',[1]),{n:2,value:1})
    assert.equal(guest[obj+16],0xab)
    assert.deepEqual(run('_N','manualStart',[0]),{n:2,value:1})
    assert.deepEqual(guest.slice(obj,obj+288),saved)
    view.setUint32(sp+4,1023,true)
    guest[1023]=65
    assert.throws(()=>coreHaptic(view,'?GetVarType@EnvelopeEffectParams@NovintHFX@@UBEDPBDPAH@Z',obj,sp),/range/)
}
