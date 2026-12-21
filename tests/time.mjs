import assert from 'node:assert/strict'
import {coreTime,coreFileTime} from '../web/win32.mjs'
const view=new DataView(new ArrayBuffer(512)),input=16,out=48,zone=128
const put=(p,values)=>values.forEach((v,i)=>view.setUint16(p+2*i,v,true))
const get=p=>Array.from({length:8},(_,i)=>view.getUint16(p+2*i,true))
let error
const call=(name,a=input,b=out,c=0)=>coreTime(view,name,a,b,c,e=>error=e)
for(const ms of [-11644473600000,-1,0,Date.UTC(2000,1,29,12,23,45,678),Date.UTC(2100,2,1)]){
    view.setBigUint64(input,coreFileTime(ms)+9999n,true)
    assert.equal(call('FileTimeToSystemTime'),1)
    assert.equal(call('SystemTimeToFileTime',out,80),1)
    assert.equal(view.getBigUint64(80,true),coreFileTime(ms))
    assert.equal(call('CompareFileTime',80,input),-1)
}
const previous=get(out)
view.setBigUint64(input,1n<<63n,true)
assert.equal(call('FileTimeToSystemTime'),0)
put(input,[1900,2,0,29,0,0,0,0])
assert.equal(call('SystemTimeToFileTime'),0)
assert.equal(error,87)
assert.deepEqual(get(out),previous)
const local=(month,day,h,m)=>{
    put(input,[2024,month,0,day,h,m,0,0])
    assert.equal(call('SystemTimeToTzSpecificLocalTime',zone,input,out),1)
    return get(out).slice(3,6)
}
view.setInt32(zone,300,true)
assert.deepEqual(local(1,1,1,0),[31,20,0])
put(zone+68,[0,11,0,1,2,0,0,0])
put(zone+152,[0,3,0,2,2,0,0,0])
view.setInt32(zone+168,-60,true)
assert.deepEqual(local(3,10,6,59),[10,1,59])
assert.deepEqual(local(3,10,7,0),[10,3,0])
assert.deepEqual(local(11,3,6,0),[3,1,0])
put(zone+68,[0,3,0,5,2,0,0,0])
put(zone+152,[0,10,0,1,2,0,0,0])
assert.deepEqual(local(1,5,12,0),[5,8,0])
assert.deepEqual(local(3,31,6,0),[31,1,0])
assert.equal(call('SystemTimeToTzSpecificLocalTime',400,input,out),0)

import {coreClock} from '../web/win32.mjs'
for(const Buffer of [ArrayBuffer,SharedArrayBuffer]){
    const mem=new DataView(new Buffer(64),8,32)
    let ticks=0,dates=0
    const clock=(api,p=5)=>coreClock(mem,api,p,16,()=>{ticks++;return 4294967314.75},()=>{dates++;return 1700000000123})
    mem.setUint8(4,0xcd)
    mem.setUint8(13,0xef)
    assert.equal(clock('QueryPerformanceFrequency'),1)
    assert.equal(mem.getBigUint64(5,true),1000000n)
    assert.equal(ticks,0)
    assert.equal(clock('QueryPerformanceCounter'),1)
    assert.equal(mem.getBigUint64(5,true),4294967314750n)
    for(const api of ['GetTickCount','clock','timeGetTime'])assert.equal(clock(api),2)
    assert.deepEqual([ticks,dates],[4,0])
    assert.equal(clock('GetSystemTimeAsFileTime'),0)
    assert.equal(mem.getBigUint64(5,true),coreFileTime(1700000000123))
    assert.equal(clock('time'),1700000000)
    assert.equal(mem.getUint32(5,true),1700000000)
    assert.equal(clock('time',0),1700000000)
    assert.deepEqual([ticks,dates,mem.getUint8(4),mem.getUint8(13)],[4,3,0xcd,0xef])
}
