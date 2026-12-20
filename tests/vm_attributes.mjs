// Reference checks for guest reservation queries. Feed the same operations,
// bytes and LastError into both generated ReMaple kernel entry points.
import assert from 'node:assert/strict'
import {coreMemory} from '../web/win32.mjs'

const base=65536,page=4096,out=513,rows=[]
for(const Memory of [ArrayBuffer,SharedArrayBuffer]){
    const guest=new Uint8Array(new Memory(1048592),8,1048576)
    const view=new DataView(guest.buffer,8,guest.length)
    let error
    const vm=coreMemory(guest,{alloc:()=>4096,release:p=>assert.equal(p,4096)},e=>error=e)
    const operations=['virtualAlloc','virtualFree','virtualQuery','virtualProtect']
    function check(op,args,result,code=123,values=[]){
        guest.fill(0xab,out-1,out+29)
        error=123
        assert.equal(vm[operations[op]](...args),result)
        assert.equal(error,code)
        const expected=new Uint8Array(30).fill(0xab)
        values.forEach((x,i)=>new DataView(expected.buffer).setUint32(1+i*4,x,true))
        assert.deepEqual(guest.slice(out-1,out+29),expected)
        const bytes=Array.from({length:7},(_,i)=>view.getUint32(out+4*i,true))
        if(Memory===ArrayBuffer)rows.push([op,...args,result,code,...bytes])
    }
    const query=(offset,count,protection)=>{
        const start=base+Math.floor(offset/page)*page
        check(2,[base+offset,out,28,0],28,123,[start,base,4,count*page,protection?4096:8192,protection,131072])
    }
    const protect=(offset,size,access,old)=>check(3,[base+offset,size,access,out],1,123,[old])
    const commit=(offset,size)=>check(0,[base+offset,size,4096,4],base+Math.floor(offset/page)*page)
    check(0,[0,3*page,8192,4],base)
    query(1,3,0)
    commit(page+1,1)
    query(0,1,0);query(page,1,4);query(2*page,1,0)
    check(3,[base+page,4097,2,out],0,487)
    query(page,1,4)
    commit(0,3*page)
    query(0,3,4)
    for(const access of [1,2,16,32,64,4]){
        protect(page-1,2,access,4)
        query(1,access===4?3:2,access)
        query(page+1,access===4?2:1,access)
        query(2*page,1,4)
        commit(page-1,2)
        query(1,access===4?3:2,access)
        protect(0,3*page,4,access)
    }
    protect(page,1,2,4)
    for(const [address,n,access,dest,code] of [
        [base,0,4,out,87],[base,1,8,out,87],[base,1,4,0,87],[base,1,4,guest.length-3,87],
        [base-1,2,2,out,487],[base,0xffffffff,1,out,487],[base+2*page,4097,1,out,487]
    ])check(3,[address,n,access,dest],0,code)
    query(0,1,4);query(page,1,2);query(2*page,1,4)
    for(const [address,dest,n] of [[base,0,28],[base,out,27],[base,guest.length-27,28],[guest.length,out,28]])
        check(2,[address,dest,n,0],0,87)
    check(1,[base+page,1,16384,0],1)
    query(page,1,0)
    check(3,[base,3*page,1,out],0,487)
    query(0,1,4);query(2*page,1,4)
    commit(page,1);query(0,3,4)
    check(1,[base,0,32768,0],1)
    check(3,[base,1,4,out],0,487)
}
console.log(JSON.stringify(rows))
