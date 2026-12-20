// Generate the guest trace and expected results from the ReBF2 implementation.
import assert from 'node:assert/strict'
import {coreMemory} from '../web/win32.mjs'
const guest=new Uint8Array(1048576),page=4096,base=65536
let error,owned=false
const steps=[]
const memory=coreMemory(guest,{
    alloc(n){assert(!owned);owned=true;return 4096},
    release(p){assert(owned && p===4096);owned=false}
},code=>error=code)
const alloc=(a,b,c,d=4)=>step(1,a,b,c,d)
const free=(a,b,c=0x4000)=>step(0,a,b,c,0)
function step(op,a,b,c,d){
    error=123
    const result=op?memory.virtualAlloc(a,b,c,d):memory.virtualFree(a,b,c)
    const region=memory.regions.get(base)
    assert.equal(owned,!!region)
    const data=[op,a,b,c,d,result,error,region?.size??0]
    for(let i=0;i<3;i++){
        const start=base+i*page
        const mark=region?.pages[i]??2
        if(mark!==2)assert(guest.subarray(start,start+page).every(b=>b===guest[start]))
        data.push(mark,mark===2?0:guest[start])
        // Dirty even decommitted pages to expose incorrect preservation on recommit.
        if(mark!==2)guest.fill(31+i,start,start+page)
    }
    steps.push(data)
}
alloc(0,0,0x3000)
alloc(0,1,0x1000,2)
alloc(0,1,0x8000)
alloc(0,0xffffffff,0x1000)
for(const type of [0x1000,0x2000,0x3000]){
    alloc(0,8193,type)
    alloc(base,12288,0x1000)
    alloc(base+4095,2,0x1000)
    free(base+4095,2)
    alloc(base+8191,2,0x1000)
    alloc(base,1,0x1000)
    for(const offset of [0,1,4095,4096,8191,12287,12288]){
        for(const length of [0,1,2,4096,0xffffffff]){
            free(base+offset,length)
            alloc(base+offset,length,0x1000)
        }
    }
    free(base+4096,0,0x8000)
    free(base,4096,0x8000)
    free(base,0,0xc000)
    alloc(base,4096,0x2000)
    free(base,0)
    free(base,0,0x8000)
    free(base,0,0x8000)
    alloc(base,4096,0x1000)
}
assert(!owned)
console.log(JSON.stringify(steps))
