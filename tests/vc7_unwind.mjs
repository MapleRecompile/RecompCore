// Drive a guest cleanup through the linked frame handler. Use the imported
// uncaught_exception as the cleanup and observe AL before its continuation.
import assert from 'node:assert/strict'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const {dispatcher}=await import(pathToFileURL(resolve(process.argv[2],'tests/guest_dispatch.mjs')))
const step=Number(process.argv[3])
const {w,r,get,put,symbols,host,threads,execute,build}=await dispatcher()
assert(await execute('msvcp71.dll'))
const api='?uncaught_exception@std@@YA_NXZ'
const pc=symbols.get('msvcp71.dll!'+api)
const frameHandler=symbols.get('msvcr71.dll!__CxxFrameHandler')
const crt=symbols.get('msvcr71.dll!__uncaught_exception')
assert(pc&&frameHandler&&crt)
const sp=0xefffe00,ret=0xfdfff00,frame=sp+128,rec=0x30100,info=rec+128,table=info+32
function observe(end,unwind){
    let inline=0,fallback=0
    for(let i=0;i<1000&&r[8]!==end;i++){
        const status=w.run(step,threads.id)
        if(status===1){
            assert.equal(r[8],crt)
            fallback++
            host()
        }else if(status===0)inline++
        else assert.equal(status,10)
    }
    assert.equal(r[8],end)
    assert.equal(r[0]&255,+unwind)
    assert.equal(fallback,+unwind)
    if(!unwind)assert(inline)
    return r[0]&255
}
function normal(){
    w.enter(pc,sp);put(sp,ret)
    return observe(ret,false)
}
const states=[normal()]
put(rec,0xe06d7363);put(rec+4,2)
put(info,0x19930520);put(info+4,2);put(info+8,table)
put(frame+8,1)
for(let i=0;i<2;i++){put(table+i*8,i-1);put(table+i*8+4,pc)}
w.enter(frameHandler,sp);put(sp,ret);put(sp+4,rec);put(sp+8,frame)
r[0]=info;host()
for(const state of [0,0xffffffff]){
    assert.equal(get(frame+8),state)
    assert.equal(r[8],pc)
    states.push(observe(0xfff0010,true))
    host()
}
assert.deepEqual([r[8],r[4],r[0]],[ret,sp+4,1])
states.push(normal())
console.log(JSON.stringify({wasm:build,api,states}))
