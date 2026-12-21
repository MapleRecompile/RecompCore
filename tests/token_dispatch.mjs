// Exercise the same empty-token cases as policy_guest.cpp through linked BF2 imports.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {advapi} from './advapi_dispatch.mjs'
const {call,get,put,teb,p}=await advapi(process.argv[2],process.argv[3],'advapi32.dll!OpenProcessToken')
const cases=JSON.parse(readFileSync(new URL('token_cases.json',import.meta.url)))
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
