// Exercise the same empty-token cases as policy_guest.cpp through linked BF2 imports.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const source=resolve(process.argv[2],'tests/guest_dispatch.mjs')
const {dispatcher}=await import(pathToFileURL(source))
const {w,r,get,put,teb,host,threads,symbols,build}=await dispatcher({audio:()=>{}})
assert.equal(build,process.argv[3])
const cases=JSON.parse(readFileSync(new URL('token_cases.json',import.meta.url)))
const sp=0xefffe00,ret=0xfdfff00,p=0x30000
w.enter(symbols.get('advapi32.dll!OpenProcessToken'),sp)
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
for(const [access,disable,count,prev,size,ok,error,out,needed] of cases){
    assert.equal(call('advapi32.dll!OpenProcessToken',0xffffffff,access,p),1)
    const token=get(p)
    put(p+4,count);put(p+8,17);put(p+12,0);put(p+16,2)
    put(p+20,77);put(p+24,88);put(p+28,99);put(teb+52,123)
    const adjust=()=>call('advapi32.dll!AdjustTokenPrivileges',token,disable,p+4,size,prev?p+20:0,p+24)
    assert.deepEqual([adjust(),get(teb+52),get(p+20),get(p+24),get(p+28)],[ok,error,out,needed,99])
    assert.equal(call('kernel32.dll!CloseHandle',token),1)
    assert.deepEqual([adjust(),get(teb+52)],[0,6])
}
