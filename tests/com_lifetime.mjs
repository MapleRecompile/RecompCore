// The same linked imports and vtables run against both web trees.
import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
const {dispatcher,digest}=await import(pathToFileURL(resolve(process.argv[2],'tests/guest_dispatch.mjs')))
const {w,r,guest,get,put,host,symbols,threads,cpuBytes,teb,build,video}=await dispatcher({audio:()=>{}})
const p=0x30000,out=p+32,v=p+64,bad=guest.length-3,rows=[]
const create='dinput8.dll!DirectInput8Create',clear='oleaut32.dll!VariantClear'
const iid=Buffer.from('308079bf3a48a24daa995d64ed369700','hex')
w.enter(symbols.get(create),0xefffe00)
put(teb+52,77)
let depth=0
function call(name,...args){
    const pc=typeof name==='number'?get(get(args[0])+4*name):symbols.get(name)
    assert(pc,String(name))
    const sp=0xefffe00-256*depth,ret=0xfdfff00+16*depth,id=threads.id
    const saved=depth++?cpuBytes.slice():null
    r[8]=pc;r[4]=sp
    for(const i of [3,5,6,7])r[i]=0xc000+i
    put(sp,ret)
    args.forEach((x,i)=>put(sp+4+4*i,x))
    host()
    assert.equal(r[8],ret)
    assert.equal(r[4],sp+4+args.length*4)
    for(const i of [3,5,6,7])assert.equal(r[i],0xc000+i)
    assert.equal(threads.id,id)
    assert.equal(get(teb+52),77)
    const value=r[0]
    rows.push([name,value,depth,id,digest(cpuBytes),digest(guest.subarray(sp,sp+32)),
        digest(guest.subarray(p,p+128)),Array.from(video.objects,([k,o])=>[k,o.refs])])
    if(saved)cpuBytes.set(saved)
    depth--
    return value
}
function input(){
    guest.set(iid,p)
    assert.equal(call(create,0x400000,0x800,p,out,0),0)
    return get(out)
}
const a=input(),b=input()
assert.equal(call(0,a,p,out),0)
assert.equal(get(out),a)
guest.set(Buffer.from('0000000000000000c000000000000046','hex'),p)
assert.equal(call(0,a,p,p),0)
assert.equal(get(p),a)
guest.fill(255,p,p+16)
assert.equal(call(0,a,p,out),0x80004002)
assert.equal(get(out),0)
put(out,123)
assert.equal(call(0,a,bad,out),0x80004003)
assert.equal(get(out),0)
assert.equal(call(0,a,p,bad),0x80004003)
assert.equal(call(1,a),4)
for(const n of [3,2,1])assert.equal(call(2,a),n)
let finalized=0
const obj=video.objects.get(a),finish=obj.dispose
obj.dispose=()=>{
    finalized++
    assert(!video.objects.has(a))
    assert(guest.subarray(v,v+16).every(x=>x===0))
    assert.equal(call(clear,v),0)
    assert.equal(call(1,b),2)
    assert.equal(call(2,b),1)
    finish?.call(obj)
}
put(v,13);put(v+8,a)
assert.equal(call(clear,v),0)
assert.equal(finalized,1)
assert.equal(call(2,b),0)
assert(!video.objects.has(b))
console.log(JSON.stringify({wasm:build,rows}))
