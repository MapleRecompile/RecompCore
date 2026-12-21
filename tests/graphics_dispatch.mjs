// Installed only inside the archived consumer fixtures. Keep the fixture's bounded
// resource memory (including its end-of-buffer cases) separate from the Wasm stack.
import assert from 'node:assert/strict'
import {graphics as create} from '../web/d3d9.mjs'
import {dispatcher,digest} from './guest_dispatch.mjs'

const vm=await dispatcher({audio:()=>{}})
const {r,w,cpuBytes,threads,hostSlow,put,get,teb}=vm
const sp=0xefffe00,ret=0xfdfff00
const rows=[]
export function graphics(env){
    const video=create(env)
    const invoke=video.invoke,queued=video.invokeQueued
    let result
    vm.video.invoke=(pc,arg)=>result=invoke(pc,arg)
    vm.video.shouldYield=video.shouldYield
    function record(pc,route,value,args){
        const key=env.imports.get(pc).join('!')
        const refs=Array.from(video.objects,([ptr,obj])=>[ptr,obj.type,obj.refs])
        rows.push([key,route,value,args,digest(env.guest),refs,threads.id,get(teb+52),
            digest(cpuBytes),digest(vm.guest.subarray(sp,sp+96))])
    }
    video.invoke=(pc,arg)=>{
        const [dll,name]=env.imports.get(pc)
        if(!rows.length)w.enter(pc,sp)
        const thread=threads.id
        r[8]=pc;r[4]=sp
        for(const i of [3,5,6,7])r[i]=0x12300+i
        put(teb+52,77)
        put(sp,ret)
        const args=[]
        for(let i=0;i<22;++i){
            const v=arg(i)
            if(v!==undefined)args.push(v>>>0)
            put(sp+4*i+4,v??0)
        }
        result=null
        hostSlow(dll,name,dll+'!'+name,sp,ret,...args.slice(0,4))
        assert(result,name)
        assert.equal(result.n,args.length,name)
        assert.equal(r[8],ret,name)
        assert.equal(r[4],sp+4*(1+args.length),name)
        assert.equal(threads.id,thread,name)
        assert.equal(get(teb+52),77,name)
        for(const i of [3,5,6,7])assert.equal(r[i],0x12300+i,name)
        assert.equal(r[0],result.value>>>0,name)
        record(pc,'hostSlow',r[0],args)
        // hostSlow already invoked any deferred callback.
        return {n:result.n,value:typeof result.value==='function'?0:result.value}
    }
    video.invokeQueued=(pc,stack,n)=>{
        const args=Array.from({length:n},(_,i)=>env.get(stack+4*(i+1)))
        const value=queued(pc,stack,n)
        record(pc,'queued',value,args)
        return value
    }
    return video
}
export function report(){
    assert(rows.length)
    console.log(JSON.stringify({wasm:vm.build,rows}))
}
