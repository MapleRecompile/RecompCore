import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {corePeResources,coreLoadStringA} from '../web/pe_resources.mjs'
import {coreSingleBytePage} from '../web/win32.mjs'

const view=new DataView(new ArrayBuffer(0x20100),0x100),base=0x10000
const guest=new Uint8Array(view.buffer,view.byteOffset,view.byteLength)
const words=JSON.parse(readFileSync(new URL('./pe_image.json',import.meta.url)))
const put=(off,n)=>view.setUint32(base+off,n,true)
for(const [off,n] of words)put(off,n)
put(536,6) // RT_STRING
put(584,2) // IDs 16..31
let p=1040
const strings=Array(16).fill('')
strings[0]='Hi'
strings[2]='A€é\u2603'
strings[15]='Z'
for(const s of strings){
    view.setUint16(base+p,s.length,true)
    p+=2
    for(const c of s){
        view.setUint16(base+p,c.charCodeAt(0),true)
        p+=2
    }
}
put(676,p-1040)
const image={base,size:4096,rva:512,bytes:256}
let last
const error=e=>last=e,out=0x18000
const lookup=corePeResources(view,(_,h)=>h===base?image:null,coreSingleBytePage(1252),error)
const load=coreLoadStringA(view,lookup,error)
guest.fill(0xcd,out-1,out+8)
assert.equal(load(base,18,out,64),4)
assert.deepEqual([...guest.subarray(out-1,out+6)],[0xcd,65,128,233,63,0,0xcd])
assert.equal(load(base,18,out,3),2)
assert.deepEqual([...guest.subarray(out,out+4)],[65,128,0,63])
assert.equal(load(base,31,out,2),1)
assert.deepEqual([...guest.subarray(out,out+2)],[90,0])
assert.equal(load(base,17,out,4),0)
assert.equal(guest[out],0)
assert.equal(load(base,16,out,1),0)
assert.equal(guest[out],0)
for(const [h,id,ptr,capacity,code] of [
    [base,16,0,10,998],[base,16,guest.length-2,3,998],[base,16,out,0,87],
    [base,16,out,0xffffffff,87],[base,65536,out,8,87],[0,16,out,8,126],[base,32,out,8,1814]
]){
    last=undefined
    guest[out]=0xcd
    assert.equal(load(h,id,ptr,capacity),0)
    assert.equal(last,code)
    assert.equal(guest[out],0xcd)
}
for(const bytes of [1,4,7,p-1040-1]){
    put(676,bytes)
    assert.equal(load(base,31,out,20),0)
    assert.equal(last,1812)
    assert.equal(guest[out],0xcd)
}
assert.throws(()=>coreLoadStringA(view,lookup,error,65001),/single-byte/)
