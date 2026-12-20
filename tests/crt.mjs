import assert from 'node:assert/strict'
import {coreZoneOffset,coreLocalCalendar,coreEnvironment,coreLdexp,coreFrexp,coreModf,coreStreamWrite} from '../web/crt.mjs'

for(const x of [0,-0,1,-1,Number.MIN_VALUE,-Number.MIN_VALUE,Number.MAX_VALUE,
    2**-1022,2**-1022-Number.MIN_VALUE,1-Number.EPSILON/2,Infinity,-Infinity,NaN]){
    const [mantissa,exponent]=coreFrexp(x)
    if(x&&Number.isFinite(x))assert(Math.abs(mantissa)>=0.5&&Math.abs(mantissa)<1)
    assert.equal(coreLdexp(mantissa,exponent),x)
}
assert.equal(coreLdexp(Number.MIN_VALUE,1074),1)
assert.equal(coreLdexp(Number.MAX_VALUE,-2046),2**-1022)
assert.equal(coreLdexp(2**1023,-2098),0)
assert.equal(coreLdexp(1.5*2**1023,-2098),Number.MIN_VALUE)
assert.equal(coreLdexp(-1,-2147483648),-0)
assert.equal(coreLdexp(-Number.MIN_VALUE,2147483647),-Infinity)
assert.equal(coreLdexp(-0,2147483647),-0)
assert.equal(coreLdexp(Infinity,-2147483648),Infinity)
for(const [x,i,f] of [[-0,-0,-0],[-2,-2,-0],[-0.5,-0,-0.5],[2.75,2,0.75],
    [Infinity,Infinity,0],[-Infinity,-Infinity,-0],[NaN,NaN,NaN]])
    assert.deepEqual(coreModf(x),[i,f])

let errno=0
const error=n=>{errno=n}
const bytes=Uint8Array.of(1,2,3)
const stream={stream:true,f:{}}
assert.equal(coreStreamWrite({},null,bytes,error),false)
assert.equal(errno,9)
for(const [win32Error,expected] of [[5,13],[6,9],[8,12],[112,28],[123,5]]){
    stream.error=false
    const fs={write(){throw Object.assign(Error('file error'),{win32Error})}}
    assert.equal(coreStreamWrite(fs,stream,bytes,error),false)
    assert.equal(errno,expected)
    assert(stream.error)
}
assert.throws(()=>coreStreamWrite({write(){throw Error('unexpected')}},stream,bytes,error),/unexpected/)
assert(coreStreamWrite({write(h,data){assert.equal(h,stream);assert.equal(data,bytes)}},stream,bytes,error))
assert(stream.error)

for(const invalid of [{A:'1',a:'2'},{'A=B':'x'},{x:'\0'},{x:3},{'':'x'}])
    assert.throws(()=>coreEnvironment(invalid),/invalid guest environment/)
assert.equal(coreZoneOffset('UTC0'),0)
assert.equal(coreZoneOffset('IST-5:30'),-19800)
assert.equal(coreZoneOffset('ABC+3:01:05'),10865)
for(const invalid of ['PST8PDT','UTC24','UTC0:60',''])assert.equal(coreZoneOffset(invalid),null)
assert.deepEqual(coreLocalCalendar(0,3600),[0,0,23,31,11,69,3,364,0])
assert.deepEqual(coreLocalCalendar(Date.UTC(2024,1,29,17)/1000,-28800),[0,0,1,1,2,124,5,60,0])

import {coreDllOnExit} from '../web/crt.mjs'
{
    const guest=new Uint8Array(128),view=new DataView(guest.buffer)
    const get=p=>view.getUint32(p,true),put=(p,v)=>view.setUint32(p,v,true)
    const live=new Map([[64,16]])
    put(4,64);put(8,68);put(64,123)
    const before=guest.slice()
    const heap={get,put,live,alloc:()=>0,retire:()=>assert.fail('released on failure')}
    assert.equal(coreDllOnExit(guest,456,4,8,heap),0)
    assert.deepEqual(guest,before)
    assert(live.has(64))
    heap.alloc=n=>{assert.equal(n,8);return 96}
    heap.retire=p=>{assert.equal(p,64);assert(live.delete(p))}
    assert.equal(coreDllOnExit(guest,456,4,8,heap),456)
    assert.deepEqual([4,8,96,100].map(get),[96,104,123,456])
    assert(!live.size)
}
