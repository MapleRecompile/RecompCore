import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {advapi} from './advapi_dispatch.mjs'

const {values,rows}=JSON.parse(readFileSync(new URL('registry_cases.json',import.meta.url)))
const {call,get,put,teb,p,guest}=await advapi(process.argv[2],process.argv[3],'advapi32.dll!'+rows[0][0])
const loc={root:0x80000001}
let next=p
for(const [name,value] of Object.entries(values)){
    loc[name]=next
    if(typeof value==='string'){
        guest.set(Buffer.from(value+'\0'),next)
        next+=32
    }else{put(next,value);next+=4}
}
function resolve(x){
    if(typeof x==='number')return x
    if(x.startsWith('*'))return get(resolve(x.slice(1)))
    assert(Object.hasOwn(loc,x),x)
    return loc[x]
}
put(teb+52,77)
for(const [api,args,status,outputs] of rows){
    assert.equal(call('advapi32.dll!'+api,...args.map(resolve)),status,api)
    assert.equal(get(teb+52),77,api)
    for(const [key,value] of Object.entries(outputs))assert.equal(get(resolve(key)),resolve(value),api+' '+key)
}
