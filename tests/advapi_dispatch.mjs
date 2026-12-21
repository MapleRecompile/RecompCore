import assert from 'node:assert/strict'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

export async function advapi(project,expected,first){
    const source=resolve(project,'tests/guest_dispatch.mjs')
    const {dispatcher}=await import(pathToFileURL(source))
    const {w,r,guest,get,put,teb,host,threads,symbols,build,attached}=await dispatcher({audio:()=>{}})
    assert.equal(build,expected)
    const sp=0xefffe00,ret=0xfdfff00,p=0x30000
    w.enter(symbols.get(first),sp)
    function call(key,...args){
        const pc=symbols.get(key)
        assert(pc,key)
        const tid=threads.id
        r[8]=pc
        r[4]=sp
        for(const i of [3,5,6,7])r[i]=0xabc0+i
        put(sp,ret)
        args.forEach((arg,i)=>put(sp+4+i*4,arg))
        host()
        assert.equal(threads.id,tid)
        assert.equal(r[8],ret)
        assert.equal(r[4],sp+4+args.length*4)
        for(const i of [3,5,6,7])assert.equal(r[i],0xabc0+i)
        return r[0]
    }
    return {call,get,put,teb,p,guest,attached}
}
