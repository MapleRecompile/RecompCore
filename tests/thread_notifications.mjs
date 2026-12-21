import assert from 'node:assert/strict'
import {advapi} from './advapi_dispatch.mjs'

const key='kernel32.dll!DisableThreadLibraryCalls'
const {call,get,put,teb,p,guest,attached}=await advapi(process.argv[2],process.argv[3],key)
const check=(module,ok)=>{
    put(teb+52,123)
    assert.deepEqual([call(key,module),get(teb+52)],ok?[1,123]:[0,6])
}
const exe=call('kernel32.dll!GetModuleHandleA',0)
assert(exe)
check(exe,true)
for(const invalid of [0,exe+1,0xffffffff])check(invalid,false)
const name='msvcp71.dll'
guest.set(Buffer.from(name+'\0'),p)
attached.add(name)
const dll=call('kernel32.dll!GetModuleHandleA',p)
assert(dll&&dll!==exe)
check(dll,true)
check(dll,true)
attached.delete(name)
check(dll,false)
