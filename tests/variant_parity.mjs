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
    put(500,4)
    const live=new Map([[300,12],[500,6]])
    const alloc=n=>{assert(n<=16&&live.size===2);live.set(1024,n);return 1024}
    const release=p=>assert(live.delete(p))
    const status=coreCopyVariant(g,144,128,indirect,{alloc,release,allocationSize:p=>live.get(p)})
    console.log([status,live.size,...g.slice(128,160),...g.slice(1024,1040)].join(' '))
    assert.equal(coreClearVariant(g,144,release),0)
    assert.deepEqual([...live.keys()],[300,500])
}
