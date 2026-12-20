import assert from 'node:assert/strict'
import {coreSeh} from '../web/seh.mjs'

for(const BufferType of [ArrayBuffer,SharedArrayBuffer]){
    const guest=new Uint8Array(new BufferType(65536)),view=new DataView(guest.buffer)
    const get=p=>view.getUint32(p,true),put=(p,x)=>view.setUint32(p,x,true)
    const r=new Uint32Array(9),teb=256,frame=0x9000,record=0x2000,table=0x3000,info=0x4000
    const end=0xffffffff
    const words=(p,...a)=>a.forEach((x,i)=>put(p+4*i,x))
    const continuations=[]
    function callback(pc,args,done,cdecl){continuations.push({pc,args,done,cdecl,saved:r.slice()})}
    function resume(result){
        const next=continuations.pop()
        r.set(next.saved)
        next.done(result)
    }
    const seh=coreSeh({guest,r,get,put,teb,callback,continuations,terminate:assert.fail})
    words(teb,end,0xa000,0x7000)
    r[4]=0x8000
    words(frame,end,123,table,2)
    words(table,end,0,111,0,0,222,1,0,333)
    assert.throws(()=>seh.local(frame,3,0,assert.fail),/unreachable/)
    assert.equal(get(frame+12),2)
    put(table+12,1)
    assert.throws(()=>seh.local(frame,end,0,assert.fail),/cyclic/)
    assert.equal(get(frame+12),2)
    assert.equal(continuations.length,0)
    put(table+12,0)
    let result
    seh.local(frame,end,88,value=>result=value)
    for(const [pc,level] of [[333,1],[222,0],[111,end]]){
        assert.equal(r[5],88)
        assert.equal(get(frame+12),level)
        assert.equal(continuations.at(-1).pc,pc)
        resume()
    }
    assert.equal(result,1)
    words(record,0xe06d7363,2)
    words(info,0x19930520,1,table,0,0)
    put(frame+8,0);put(table,0)
    assert.throws(()=>seh.cppFrame(record,frame,info,assert.fail),/invalid C\+\+ unwind/)
    put(record+4,0);put(info+12,1);put(record+28,0x5000)
    assert.throws(()=>seh.cppFrame(record,frame,info,assert.fail),/invalid C\+\+ catch/)
    put(info+16,table)
    words(table,0,1,2,1,0x5100)
    assert.throws(()=>seh.cppFrame(record,frame,info,assert.fail),/try range/)
    put(table+4,0);put(table+12,0)
    assert.throws(()=>seh.cppFrame(record,frame,info,assert.fail),/handler count/)
    put(table+12,1);words(0x5100,0,0x5200,0,100)
    guest.fill(65,0x5208,0x5408)
    assert.throws(()=>seh.cppFrame(record,frame,info,assert.fail),/unterminated/)
    put(0x520c,0);put(0x500c,0x5500)
    assert.throws(()=>seh.cppFrame(record,frame,info,assert.fail),/type count/)
    words(0x5500,1,0x5600);words(0x5600,2,0x5200)
    seh.cppFrame(record,frame,info,x=>assert.equal(x,1))
    put(0x5100,8)
    assert.throws(()=>seh.cppFrame(record,frame,info,assert.fail),/foreign/)
    assert.equal(continuations.length,0)
    assert.throws(()=>seh.cppFrame(record,frame,0,assert.fail),/invalid exception address/)
    assert.throws(()=>seh.handler(record,0,0,assert.fail),/invalid exception stack/)
    put(teb+0x204,123)
    seh.restore(undefined)
    assert.equal(seh.snapshot(),123)
    seh.restore(0)
    assert.equal(seh.exchange(100),0)
    const state=seh.snapshot()
    seh.exchange(0);seh.restore(state)
    assert.equal(seh.snapshot(),100)
    seh.unhandled(record,x=>result=x)
    assert.equal(continuations[0].cdecl,false)
    assert.deepEqual(continuations[0].args,[record])
    seh.unhandled(record,x=>assert.equal(x,1))
    resume(end)
    assert.equal(result,end)
    assert.equal(seh.exchange(0),100)
    const entry=0x6000,stub=0x5f00,slot=0x6200
    put(teb,frame)
    words(frame,end,entry)
    put(entry+1,info);guest[entry+5]=0xe9
    guest.set([0xff,0x25],stub)
    words(slot,0x1234,0x1234)
    for(const [opcode,target,iat,match] of [
        [0xb8,stub,slot,true],[0xb8,stub,slot+4,false],[0xb9,stub,slot,false],
        [0xb8,guest.length-5,slot,false],[0xb8,stub,guest.length-3,false]
    ]){
        guest[entry]=opcode
        put(entry+6,target-entry-10);put(stub+2,iat)
        r[4]=0x8000;r[0]=99
        const runtime=coreSeh({guest,r,get,put,teb,callback,continuations,terminate:assert.fail,
            isCppHandler:(address,iat)=>address===0x1234&&iat===slot})
        runtime.raise(1024,2048)
        assert.equal(continuations.pop().pc,match?0x1234:entry)
        assert.equal(r[0],match?info:99)
    }
    r[4]=0x8000
    put(teb,frame);put(frame,frame)
    assert.throws(()=>seh.raise(1024,2048),/cyclic exception registration/)
}
