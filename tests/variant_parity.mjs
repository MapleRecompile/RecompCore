import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
import {coreCopyVariant,coreClearVariant} from '../web/win32.mjs'
for(const [vt,a,b,indirect] of JSON.parse(readFileSync(0,'utf8'))){
    const g=new Uint8Array(8192),v=new DataView(g.buffer)
    const word=(p,n)=>v.setUint16(p,n,true),put=(p,n)=>v.setUint32(p,n,true)
    word(128,vt);put(136,a);put(140,b)
    word(144,3);put(152,4)
    put(200,0x10203040);put(204,0x90807060)
    if(vt===0x400c){word(200,3);put(208,77)}
    if(vt===0x4008)put(200,304)
    put(300,6);word(304,65);word(308,66)
    put(500,4);put(600,2);word(606,1)
    let refs=1
    const interfaces={
        has:p=>p===800,
        retain:p=>{assert.equal(p,800);refs++},
        drop:p=>{assert.equal(p,800);refs--}
    }
    if(vt===0x4009||vt===0x400d)put(200,800)
    const live=new Map([[300,12],[500,6],[600,8]])
    const alloc=n=>{assert(n<=16&&live.size===3);live.set(1024,n);return 1024}
    const release=p=>assert(live.delete(p))
    // The WZ reader may borrow a framed empty string outside the kit heap.
    // Check the strict allocator policy independently before granting the loan.
    const ops={alloc,release,interfaces,allocationSize:p=>live.get(p)}
    if(vt===8&&a===404){
        const before=g.slice()
        assert.equal(coreCopyVariant(g,144,128,indirect,ops),0x80070057)
        assert.deepEqual(g,before)
        ops.allocationSize=p=>p===400?6:live.get(p)
    }
    const status=coreCopyVariant(g,144,128,indirect,ops)
    console.log([status,live.size,refs,...g.slice(128,160),...g.slice(1024,1040)].join(' '))
    assert.equal(coreClearVariant(g,144,release,interfaces),0)
    assert.equal(refs,1)
    assert.deepEqual([...live.keys()],[300,500,600])
}
