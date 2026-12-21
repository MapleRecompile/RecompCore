import assert from 'node:assert/strict'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const {dispatcher}=await import(pathToFileURL(resolve(process.argv[2],'tests/guest_dispatch.mjs')))
const {w,r,host,put,get,teb,threads,symbols,build}=await dispatcher()
const step=Number(process.argv[3]),sp=0xefffe00,ret=0xfdfff00
const entries={}
for(const api of ['malloc']){
    const pc=symbols.get('msvcr71.dll!'+api)
    assert(pc)
    for(const inline of [false,true]){
        w.enter(pc,sp)
        put(teb+0x400,0)
        put(sp,ret);put(sp+4,0xffffffff)
        if(inline){
            let status
            for(let i=0;i<3&&!status;i++)status=w.run(step,threads.id)
            assert.equal(status,10)
        }else host()
        assert.deepEqual([r[0],get(teb+0x400),r[8],r[4]],[0,12,ret,sp+4])
    }
    entries[api]={words:1,calls:2}
}
console.log(JSON.stringify({wasm:build,entries}))
