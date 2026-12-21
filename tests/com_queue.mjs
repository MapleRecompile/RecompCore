import assert from 'node:assert/strict'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const guest=new Uint8Array(65536),view=new DataView(guest.buffer)
const get=p=>view.getUint32(p,true),put=(p,v)=>view.setUint32(p,v,true)
// A queued texture and the JS vtable must observe one refcount.
const {graphics}=await import(pathToFileURL(resolve(process.argv[2],'web/d3d9.mjs')))
let heap=4096
const video=graphics({guest,view,get,put,imports:new Map(),alloc:n=>(heap+=n)-n,
    bindQueued(){},gpu:{synchronousDraws:true,create(){},command(){}},
    handles:new Map([[1,{width:64,height:32}]])})
const rows=[]
function record(path,ptr,i,value){
    rows.push([path,ptr,i,value,get(ptr),get(68),Array.from(video.objects,([k,o])=>[k,o.refs])])
    return value
}
const method=(ptr,i)=>get(get(ptr)+4*i)
function call(ptr,i,...args){
    const result=video.invoke(method(ptr,i),k=>[ptr,...args][k])
    assert.equal(result.n,args.length+1)
    return record("js",ptr,i,result.value)
}
const pp=256
;[64,32,22,1,0,0,1,1,1,1,75,2,0,0].forEach((v,i)=>put(pp+4*i,v))
const root=video.create(32)
assert.equal(call(root,16,0,1,1,80,pp,32),0)
const device=get(32)
function texture(){
    assert.equal(call(device,23,4,4,1,0,21,0,36,0),0)
    return get(36)
}
const a=texture(),b=texture(),c=texture()
const release=method(a,2)
function queued(ptr,i){
    put(68,ptr)
    return record('queue',ptr,i,video.invokeQueued(method(ptr,i),64,1))
}
const bind=p=>assert.equal(call(device,65,0,p),0)
assert.equal(queued(a,1),2)
assert.equal(call(a,2),1)
bind(a)
assert.equal(queued(a,2),1)
if(process.argv[3]==='--replay'){
    bind(b)
    assert(!video.objects.has(a))
    assert.equal(queued(b,2),1)
    bind(0)
    assert.equal(queued(c,2),0)
    for(const ptr of [device,root])assert.equal(call(ptr,2),0)
    assert.equal(video.objects.size,0)
    console.log(JSON.stringify(rows))
}else{
    const first=video.objects.get(a),dispose=first.dispose
    first.dispose=()=>{bind(c);dispose.call(first)}
    bind(b)
    assert.equal(video.objects.get(b).refs,1)
    assert.equal(video.objects.get(c).refs,2)
    assert.throws(()=>video.invokeQueued(release,64,1),/receiver/)
    assert.equal(call(c,2),1)
    const last=video.objects.get(c),finish=last.dispose
    last.dispose=()=>{bind(b);finish.call(last)}
    const unbind=video.objects.get(device).releaseBindings
    unbind()
    assert.equal(video.objects.get(b).refs,2)
    unbind()
    for(const ptr of [b,device,root])assert.equal(call(ptr,2),0)
    assert.equal(video.objects.size,0)
}
