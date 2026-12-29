import assert from 'node:assert/strict'
import {coreFileVersionA} from '../web/file_version.mjs'

const guest=new Uint8Array(0x30000).fill(0xcd)
const view=new DataView(guest.buffer)
const read=p=>view.getUint32(p,true)
const set=(p,n)=>view.setUint16(p,n,true)
const data=0x11000, block=0x14000, path=0x20000, ptr=path+512, count=ptr+4
const align=n=>(n+3)&~3
let cursor=data
function record(key,value,children){
    const base=cursor
    cursor+=6
    for(const c of key+'\0'){set(cursor,c.charCodeAt(0));cursor+=2}
    cursor=align(cursor)
    const text=typeof value==='string'
    set(base+4,+text)
    set(base+2,text?value.length+1:value.length)
    const bytes=text?Buffer.from(value+'\0','utf16le'):value
    guest.set(bytes,cursor)
    cursor+=bytes.length
    children?.()
    set(base,cursor-base)
    cursor=align(cursor)
    return base
}
let name
const fixed=new Uint8Array(52)
fixed.set([0xbd,4,0xef,0xfe])
record('VS_VERSION_INFO',fixed,()=>{
    record('StringFileInfo',[],()=>record('040904B0',[],()=>{
        name=record('ProductName','ABC €')
        record('ProductVersion','1.0')
    }))
    record('VarFileInfo',[],()=>record('Translation',[9,4,176,4]))
})
let last
const api=coreFileVersionA(view,p=>p===1?{data,length:cursor-data}:null,e=>last=e)
const n=api.GetFileVersionInfoSizeA(1,ptr)
assert.equal(read(ptr),0)
assert.ok(n>200&&n<=2*(cursor-data))
assert.equal(api.GetFileVersionInfoSizeA(0,0),0)
assert.equal(api.GetFileVersionInfoA(1,0,n,guest.length-1),0)
assert.equal(last,998)
const query=key=>{
    guest.set(Buffer.from('\\'+key+'\0'),path)
    return api.VerQueryValueA(block,path,ptr,count)
}
assert.equal(api.GetFileVersionInfoA(1,0,n-1,block),0)
assert.equal(last,122)
assert.equal(query(''),0)
assert.equal(api.GetFileVersionInfoA(1,0,n,block),1)
assert.equal(guest[block+n],0xcd)
assert.equal(query(''),1)
assert.equal(read(count),52)
assert.equal(read(read(ptr)),0xfeef04bd)
assert.equal(query('VarFileInfo\\Translation'),1)
assert.equal(read(count),4)
assert.equal(read(read(ptr)),0x04b00409)
const key='StringFileInfo\\040904b0\\'
assert.equal(query(key+'missing'),0)
assert.equal(last,1814)
assert.equal(query(key+'ProductName'),1)
const p=read(ptr)
assert.ok(p>=block+n/2&&p+6<=block+n)
assert.equal(read(count),6)
assert.equal(query(key+'productversion'),1)
assert.equal(read(count),4)
assert.deepEqual([...guest.slice(p,p+6)],[65,66,67,32,128,0])
assert.equal(api.VerQueryValueA(block,path,ptr,guest.length-2),0)
for(const bytes of [0,1,65535]){
    set(block+name-data,bytes)
    assert.equal(query(key+'ProductName'),0)
    assert.equal(last,1812)
}
set(block,65535)
assert.equal(query(''),0)
