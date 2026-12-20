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

import {coreHapticObjects} from '../web/haptic.mjs'
{
    const guest=new Uint8Array(8192),view=new DataView(guest.buffer)
    const freed=[],base=2048,sp=1024,obj=64
    const symbols={get:api=>api.startsWith('novinthfx.dll!')?0xff00100:0}
    const host=coreHapticObjects(guest,view,base,symbols,p=>freed.push(p),0xfff0050)
    const ctor='??0EnvelopeEffectParams@NovintHFX@@QAE@XZ'
    assert.throws(()=>host.invoke(ctor,guest.length-63),/object range/)
    assert(guest.every(x=>x===0))
    view.setUint32(obj-4,2,true)
    for(const p of [obj,obj+64]){
        assert.equal(host.invoke(ctor,p).value,p)
        view.setUint32(p+20,p+512,true)
    }
    assert.equal(host.deleting(2,obj,2),obj-4)
    assert.deepEqual(freed,[obj+64+512,obj+512])
    view.setUint32(obj-4,0xffffffff,true)
    assert.throws(()=>host.deleting(2,obj,3),/object range/)
    assert.equal(freed.length,2)
    assert.equal(host.invoke('unrelated',obj,sp),undefined)
}

import {coreHapticSystem} from '../web/haptic.mjs'
for(const Memory of [ArrayBuffer,SharedArrayBuffer]){
    const guest=new Uint8Array(new Memory(8192)),view=new DataView(guest.buffer)
    const sys=512,out=64,devices=[{buttons:1,position:[1,2,3]}],freed=[]
    let next=2048,budget=3
    const provider=coreHapticSystem(guest,view,sys,n=>{
        if(!budget--)return 0
        next+=n
        return next-n
    },p=>freed.push(p),assert.fail,devices)
    provider.initialize()
    const start=()=>provider.invoke('?RunDevice@HapticsSystem@NovintHFX@@QAE_NPAPAVDevice@2@H@Z',sys,out,0)
    view.setUint32(out,123,true)
    assert.throws(start,/allocation failed/)
    assert.deepEqual(freed,[2192,2168,2048])
    assert.equal(view.getUint32(out,true),123)
    assert.equal(view.getUint32(sys+20,true),view.getUint32(sys+16,true))
    budget=4
    assert.deepEqual(start(),{n:2,value:1})
    const device=view.getUint32(out,true)
    const update=()=>provider.invoke('?InputUpdate@Device@NovintHFX@@QAEXXZ',device)
    update()
    const snapshot=guest.slice()
    devices[0].position=[1,2,NaN]
    assert.throws(update,/invalid haptic sample/)
    assert.deepEqual(guest,snapshot)
    assert.throws(()=>provider.invoke('?GetToolPosition@Device@NovintHFX@@QBEXQAN@Z',device,8180),/range/)
    assert.deepEqual(guest,snapshot)
}
