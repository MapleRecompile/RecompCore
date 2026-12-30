import assert from 'node:assert/strict'
import {coreGuidString,coreFileTime,coreSeek32,coreDigit,coreSpace} from '../web/win32.mjs'
import {signal} from '../web/wait.mjs'
assert.equal(coreFileTime(0),116444736000000000n)
const f={f:{size:9},pos:1}
assert.equal(coreSeek32(f,0xffffffff,2),8)
assert.throws(()=>coreSeek32(f,-2,1))
assert.equal(coreDigit(48)+coreSpace(13)+coreDigit(58)+coreSpace(14),2)
const e={kind:'CreateEventA',signaled:true}
assert.equal(signal(e,1),0)
assert.equal(signal(e,1),undefined)
const m={kind:'CreateMutexA',locked:0}
assert.equal(signal(m,1),0)
assert.equal(signal(m,2),undefined)
assert.equal(signal(m,1),0)
assert.equal(m.locked,2)
import {CoreTLS,coreThreadExit,coreReleaseSemaphore} from '../web/win32.mjs'
let tid=1,error
const tls=new CoreTLS(()=>tid,n=>error=n), slot=tls.alloc()
assert.equal(tls.set(slot,42),1)
tid=2
assert.equal(tls.get(slot),0)
assert.equal(error,0)
assert.equal(tls.free(slot),1)
assert.equal(tls.free(slot),0)
assert.equal(error,87)
tid=1
assert.equal(tls.alloc(),slot)
assert.equal(tls.get(slot),0)
// The JS profile has more slots than the 64-slot guest in tls_driver.cpp.
// Exercise the same failure and reuse cases at this profile's actual limit.
{
    const errors=new Map([[1,91],[2,92]])
    let current=1
    const local=new CoreTLS(()=>current,n=>errors.set(current,n))
    for(let i=0;i<1088;i++)assert.equal(local.alloc(),i)
    assert.equal(local.alloc(),0xffffffff)
    assert.equal(errors.get(1),8)
    assert.equal(local.set(1,42),1)
    assert.equal(local.set(2,123),1)
    current=2
    assert.equal(local.set(1,77),1)
    assert.equal(errors.get(2),92)
    assert.equal(local.get(1),77)
    assert.equal(errors.get(2),0)
    current=1
    assert.equal(errors.get(1),8)
    assert.equal(local.get(1),42)
    assert.equal(local.free(1),1)
    for(const index of [1,1088,0xffffffff]){
        for(const op of ['free','get','set']){
            errors.set(current,91)
            assert.equal(local[op](index,88),0)
            assert.equal(errors.get(1),87)
        }
    }
    assert.equal(local.alloc(),1)
    assert.equal(local.get(1),0)
    assert.equal(local.get(2),123)
    current=2
    assert.equal(local.get(1),0)
    local.set(1,77)
    local.exit(2)
    assert.equal(local.get(1),0)
}
coreThreadExit(new Map([[1,m]]),1)
assert.equal(signal(m,2),128)
const sem={kind:'CreateSemaphoreA',count:0,max:2}
assert.equal(coreReleaseSemaphore(sem,2),0)
assert.equal(coreReleaseSemaphore(sem,1),298)
assert.equal(signal(sem,1),0)
assert.equal(signal(sem,2),0)
assert.equal(signal(sem,2),undefined)
import {coreSeek,coreRegString} from '../web/win32.mjs'
assert.deepEqual(coreSeek(f,0xffffffff,0,1),{pos:4294967296})
assert.deepEqual(coreSeek(f,0xffffffff,-1,2),{pos:8})
assert.deepEqual(coreSeek(f,-1,null,0),{error:131})
assert.deepEqual(coreSeek(f,0,0,3),{error:87})
assert.deepEqual(coreSeek(null,0,0,2),{error:6})
const guest=new Uint8Array(32),bytes=Uint8Array.of(65,66)
const io={guest,put:(p,n)=>guest[p]=n,get:p=>guest[p]}
assert.equal(coreRegString(bytes,1,8,2,io),234)
assert.equal(guest[2],3)
assert.equal(guest[8],0)
assert.equal(coreRegString(bytes,1,8,2,io),0)
assert.deepEqual([...guest.slice(8,11)],[65,66,0])
import {CoreApartments,coreAllocBstr,coreClearVariant} from '../web/win32.mjs'
const com=new CoreApartments()
assert.equal(com.init(1,2),0)
assert.equal(com.init(1,2),1)
assert.equal(com.init(2,0),0)
com.uninit(1)
assert.equal(com.init(1,0),0x80010106)
com.uninit(1)
assert.equal(com.init(1,0),0)
const heap=new Uint8Array(100),view=new DataView(heap.buffer)
heap.set([65,0,0,0,66,0],60)
const addr=coreAllocBstr(heap,()=>32,60,3)
assert.deepEqual([...heap.slice(addr-4,addr+8)],[6,0,0,0,65,0,0,0,66,0,0,0])
const freed=[]
for(const type of [0x4008,8,0]){
    view.setUint16(4,type,true)
    view.setUint32(12,addr,true)
    assert.equal(coreClearVariant(heap,4,p=>freed.push(p)),0)
}
assert.deepEqual(freed,[32])
import {coreMemory} from '../web/win32.mjs'
const mem=new Uint8Array(200000).fill(7)
let next=16
const memory=coreMemory(mem,{alloc:n=>{next+=n;return next-n},release:p=>freed.push(p)},n=>error=n)
const block=memory.heapAlloc(0x100,8,8)
assert.equal(memory.processHeap,0x100)
error=123
assert.equal(memory.heapAlloc(memory.processHeap,0,0xffffffff),0)
assert.equal(error,123)
assert.equal(next,24)
assert.equal(memory.heapFree(0,0,block),0)
assert(memory.blocks.has(block))
assert.equal(mem[block],0)
assert.equal(memory.heapFree(0x100,0,block),1)
assert.equal(memory.heapFree(0x100,0,block),0)
const region=memory.virtualAlloc(0,8192,0x3000,4)
assert.equal(region,65536)
assert.equal(memory.executable(region),false)
assert.equal(memory.virtualProtect(region,4096,32,512),1)
assert.equal(memory.executable(region+4095),true)
assert.equal(memory.executable(region+4096),false)
mem[region]=mem[region+4096]=9
assert.equal(memory.virtualFree(region+2,8,0x4000),1)
assert.equal(memory.executable(region),false)
assert.equal(mem[region],0)
assert.equal(mem[region+4096],9)
assert.equal(memory.virtualFree(region,0,0x8000),1)
assert.equal(memory.virtualFree(region,0,0x8000),0)
import {serialize,deserialize} from 'node:v8'
tls.set(slot,9)
const snap=deserialize(serialize({slots:tls.slots,apartments:com.threads,blocks:memory.blocks,regions:memory.regions}))
assert.equal(snap.slots.get(slot).get(tid),9)
assert.equal(snap.apartments.get(1).refs,1)
assert(snap.blocks instanceof Set && snap.regions instanceof Map)
import {coreOpenSync,coreCloseSync} from '../web/win32.mjs'
const handles=new Map()
let serial=0
const open=(name,kind='CreateEventA')=>coreOpenSync(handles,()=>++serial,kind,name,
    ()=>({manual:false,signaled:true}),code=>error=code)
const h1=open('test'),h2=open('test')
assert.equal(error,183)
assert.equal(handles.get(h1),handles.get(h2))
assert.equal(handles.get(h2).refs,2)
assert.equal(signal(handles.get(h1),1),0)
assert.equal(signal(handles.get(h2),2),undefined)
assert.equal(open('test','CreateMutexA'),0)
assert.equal(error,6)
const restored=deserialize(serialize(handles))
assert.equal(restored.get(h1),restored.get(h2))
assert(coreCloseSync(handles,h1))
assert(!coreCloseSync(handles,h1))
assert.equal(handles.get(h2).refs,1)
assert(coreCloseSync(handles,h2))
assert.notEqual(handles.get(open('')),handles.get(open('')))
import {coreFileSize} from '../web/win32.mjs'
const sizeOf=(size,p,ex=false)=>coreFileSize(size==null?null:{f:{size}},p,ex,view,n=>error=n)
assert.equal(sizeOf(null,4),0xffffffff)
assert.equal(error,6)
assert.equal(sizeOf(0x1ffffffff,4),0xffffffff)
assert.equal(error,0)
assert.equal(view.getUint32(4,true),1)
assert.equal(sizeOf(0x100000002,4,true),1)
assert.equal(view.getBigUint64(4,true),0x100000002n)
assert.equal(sizeOf(0,98,true),0)
assert.equal(error,998)
assert.equal(sizeOf(0,0,true),0)
assert.equal(error,87)
assert.equal(sizeOf(0,0),0)
assert.equal(sizeOf(Number.MAX_SAFE_INTEGER+1,0),0xffffffff)
assert.equal(error,534)
let dropped=0
const clear=()=>coreClearVariant(heap,4,()=>assert.fail(),{
    has:p=>p===40,drop:p=>{assert.equal(p,40);dropped++;assert.equal(clear(),0)}
})
for(const type of [9,13,0x4009,0x400d]){
    view.setUint16(4,type,true)
    view.setUint32(12,40,true)
    assert.equal(clear(),0)
}
assert.equal(dropped,2)
view.setUint16(4,13,true)
view.setUint32(12,41,true)
assert.equal(clear(),0x80004002)
assert.equal(view.getUint16(4,true),13)
assert.equal(coreClearVariant(heap,98,()=>{}),0x80070057)
view.setUint16(4,8,true)
view.setUint32(12,0xffffffff,true)
assert.equal(clear(),0x80070057)
import {coreTransfer} from '../web/win32.mjs'
{
    const guest=new Uint8Array(24),view=new DataView(guest.buffer)
    const file={f:{},pos:0},data=Uint8Array.of(10,20,30)
    const fs={
        readInto(h,n,g,p){
            const row=data.subarray(h.pos,h.pos+n)
            g.set(row,p);h.pos+=row.length;return row.length
        },
        write(){throw Object.assign(Error('denied'),{win32Error:5})}
    }
    const transfer=(write=false,buffer=8,n=8,out=4,overlap=0,h=file)=>
        coreTransfer(h,buffer,n,out,overlap,write,{guest,view,fs,error:n=>error=n})
    assert(transfer())
    assert.deepEqual([...guest.slice(8,11)],[10,20,30])
    assert.equal(view.getUint32(4,true),3)
    assert(transfer())
    assert.equal(view.getUint32(4,true),0)
    assert.equal(file.pos,3)
    for(const [args,expected] of [[[true],5],[[false,22],998],[[true,8,1,22],998],
        [[false,8,1,4,4],50],[[false,8,1,4,0,null],6]]){
        assert.equal(transfer(...args),0)
        assert.equal(error,expected)
        assert.equal(file.pos,3)
    }
    assert(transfer(true,0,0))
    fs.write=()=>{throw Error('unexpected failure')}
    assert.throws(()=>transfer(true),/unexpected failure/)
}

import {coreCloseHandle} from '../web/win32.mjs'
const closeTests=new Map([[1,{kind:'thread'}],[2,{process:1}],[3,{f:{}}],
    [4,{f:{},stream:true}],[5,[]],[6,{installationPath:'key'}],[7,{proc:1}]])
const event=coreOpenSync(closeTests,()=>8,'CreateEventA','event',()=>({}),assertZero)
function assertZero(code){assert.equal(code,0)}
const flushed=[]
for(const [id,api] of [[1,'CloseHandle'],[2,'CloseHandle'],[3,'CloseHandle'],[4,'fclose'],
        [5,'FindClose'],[6,null],[7,null],[event,'CloseHandle']]){
    const close=kind=>coreCloseHandle(closeTests,id,kind,h=>flushed.push(h))
    for(const other of ['CloseHandle','FindClose','fclose'])if(other!==api){
        assert.equal(close(other),false)
        assert(closeTests.has(id))
    }
    if(api){
        assert.equal(close(api),true)
        assert.equal(close(api),false)
    }
}
assert.deepEqual(flushed,[{f:{}},{f:{},stream:true}])
assert.deepEqual([...closeTests.keys()],[6,7])

import {coreFileAttributes} from '../web/win32.mjs'
const attrs=new DataView(new ArrayBuffer(44))
const access=(file,dir=false,out=4,level=0)=>coreFileAttributes(attrs,out,level,file,dir,e=>error=e)
attrs.setUint32(40,0xdeadbeef,true)
assert.equal(access({size:0x100000003,modified:1000}),1)
assert.equal(attrs.getUint32(4,true),32)
assert.equal(attrs.getBigUint64(24,true),coreFileTime(1000))
assert.equal(attrs.getUint32(32,true),1)
assert.equal(attrs.getUint32(36,true),3)
assert.equal(attrs.getUint32(40,true),0xdeadbeef)
assert.equal(access(null),0)
assert.equal(error,2)
assert.equal(access(null,true,9),0)
assert.equal(error,998)
assert.equal(access(null,true,4,1),0)
assert.equal(error,87)
assert.equal(attrs.getUint32(36,true),3)
assert.equal(access(null,true),1)
assert.equal(attrs.getUint32(4,true),16)
assert.equal(attrs.getBigUint64(24,true),0n)
assert.equal(attrs.getBigUint64(32,true),0n)

import {coreSetFilePointer} from '../web/win32.mjs'
{
    const io=new DataView(new ArrayBuffer(12)),file={f:{size:0x100000002},pos:3}
    let last=123
    const seek=(low,ptr,origin)=>coreSetFilePointer(file,low,ptr,origin,io,n=>last=n)
    io.setUint32(8,0xffffffff,true)
    assert.equal(seek(-3,8,2),0xffffffff)
    assert.deepEqual([last,file.pos,io.getUint32(8,true)],[0,0xffffffff,0])
    assert.equal(seek(1,8,1),0)
    assert.deepEqual([file.pos,io.getUint32(8,true)],[0x100000000,1])
    for(const ptr of [9,0xffffffff,-1]){
        assert.equal(seek(1,ptr,0),0xffffffff)
        assert.deepEqual([last,file.pos,io.getUint32(8,true)],[998,0x100000000,1])
    }
    io.setUint32(8,0xffffffff,true)
    assert.equal(seek(-1,8,0),0xffffffff)
    assert.deepEqual([last,file.pos,io.getUint32(8,true)],[131,0x100000000,0xffffffff])
    assert.equal(seek(-1,0,1),0xffffffff)
    assert.deepEqual([last,file.pos],[0,0xffffffff])
}

import {coreSetEndOfFile} from '../web/win32.mjs'
{
    const end=(h,fs)=>coreSetEndOfFile(h,fs,n=>error=n)
    const handle={access:0x40000000,f:{},pos:42}
    assert.equal(end(null),0);assert.equal(error,6)
    for(const [access,pos,code] of [[0x80000000,0,5],[4,1,5],[2,-1,131],[2,2**53,87]]){
        assert.equal(end({...handle,access,pos}),0)
        assert.equal(error,code)
    }
    for(const access of [0x40000000,0x10000000,2]){
        const h={...handle,access}
        error=121
        assert.equal(end(h,{truncate:file=>assert.equal(file,h)}),1)
        assert.equal(error,121)
        assert.equal(h.pos,42)
    }
    assert.equal(end(handle,{truncate(){throw {win32Error:112}}}),0)
    assert.equal(error,112)
    assert.throws(()=>end(handle,{truncate(){throw Error('backend')}}),/backend/)
}

import {coreCopyVariant} from '../web/win32.mjs'
{
    const g=new Uint8Array(512),v=new DataView(g.buffer)
    const src=16,dst=32
    let free=160,refs=1
    const live=new Set()
    const ops={
        alloc:n=>{const p=free;free+=n;live.add(p);return p},
        release:p=>assert(live.delete(p)),
        interfaces:{has:p=>p===88,retain:()=>refs++,drop:()=>refs--}
    }
    const put=(p,t,data)=>{
        g.fill(0,p,p+16)
        v.setUint16(p,t,true)
        v.setUint32(p+8,data,true)
    }
    const copy=(indirect=false)=>coreCopyVariant(g,dst,src,indirect,ops)
    const read=p=>v.getUint32(p+8,true)
    put(dst,3,4)
    put(src,0x4003,dst+8)
    assert.equal(copy(true),0)
    assert.equal(read(dst),4)
    assert.equal(v.getUint16(dst,true),3)
    put(src,0x400c,src)
    assert.equal(copy(true),0x80070057)
    assert.equal(read(dst),4)
    put(src,0x400c,64)
    put(64,0x4014,100)
    v.setBigUint64(100,0xfedcba9876543210n,true)
    assert.equal(copy(true),0)
    assert.equal(v.getBigUint64(dst+8,true),0xfedcba9876543210n)
    put(src,8,124)
    v.setUint32(120,6,true)
    g.set([65,0,0,0,66,0],124)
    for(const i of [130,131]){
        g[i]=1
        assert.equal(copy(),0x80070057)
        assert.equal(v.getBigUint64(dst+8,true),0xfedcba9876543210n)
        assert.equal(live.size,0)
        g[i]=0
    }
    assert.equal(copy(),0)
    assert.notEqual(read(dst),124)
    assert.equal(v.getUint32(read(dst)-4,true),6)
    assert.deepEqual([...g.slice(read(dst),read(dst)+8)],[65,0,0,0,66,0,0,0])
    assert.equal(coreCopyVariant(g,dst,dst,false,ops),0)
    assert.equal(live.size,1)
    const held=read(dst)
    assert.equal(coreCopyVariant(g,dst,src,false,{...ops,alloc:()=>0}),0x8007000e)
    assert.equal(read(dst),held)
    put(src,0x4008,dst+8)
    assert.equal(copy(true),0)
    assert.notEqual(read(dst),held)
    assert.equal(live.size,1)
    put(src,13,88)
    assert.equal(copy(),0)
    assert.equal(refs,2)
    assert.equal(live.size,0)
    assert.equal(copy(),0)
    assert.equal(refs,2)
    put(src,9,92)
    assert.equal(copy(),0x80004002)
    assert.equal(refs,2)
    put(src,0x400d,120)
    assert.equal(copy(),0)
    assert.equal(read(dst),120)
    assert.equal(refs,1)
    put(dst,0xffff,0)
    put(src,8,124)
    assert.equal(copy(),0x80020008)
    assert.equal(live.size,0)
    put(src,9,88)
    assert.equal(copy(),0x80020008)
    assert.equal(refs,1)
    put(src,0x2003,0)
    assert.equal(copy(),0x80020005)
    put(src,0x4003,510)
    assert.equal(copy(true),0x80070057)
}

assert.equal(coreAllocBstr(heap,()=>{throw Error('heap exhausted 12')},60,3),0)
assert.equal(coreAllocBstr(heap,()=>{throw Error('unexpected allocator call')},0,50),0)
assert.throws(()=>coreAllocBstr(heap,()=>{throw Error('unexpected backend failure')},60,3),/backend/)

// Recommit only the missing pages, even across a checkpoint round trip.
{
    const guest=new Uint8Array(0x40000)
    let released=0,last
    const vm=coreMemory(guest,{alloc:()=>16,release:p=>{assert.equal(p,16);released++}},code=>last=code)
    const base=vm.virtualAlloc(0,0x2fff,0x2000,4)
    assert.equal(base,0x10000)
    const pages=()=>Array.from(vm.regions.get(base).pages)
    assert.deepEqual(pages(),[0,0,0])
    guest.fill(5,base,base+0x3000)
    assert.equal(vm.virtualAlloc(base+0xfff,2,0x1000,4),base)
    assert.deepEqual(pages(),[1,1,0])
    assert.equal(guest[base],0)
    assert.equal(guest[base+0x1fff],0)
    guest[base+0x1fff]=41
    vm.regions.set(base,deserialize(serialize(vm.regions.get(base))))
    assert.equal(vm.virtualAlloc(base+0x1fff,2,0x1000,4),base+0x1000)
    assert.deepEqual(pages(),[1,1,1])
    assert.equal(guest[base+0x1fff],41)
    assert.equal(guest[base+0x2000],0)
    for(const [addr,size,flag] of [[base,1,0x8000],[base+4096,0,0x8000],[base,0,0xc000]]){
        assert.equal(vm.virtualFree(addr,size,flag),0)
        assert.equal(last,87)
    }
    assert.equal(vm.virtualFree(base+0x2fff,2,0x4000),0)
    assert.equal(last,487)
    assert.equal(vm.virtualAlloc(base+1,0xffffffff,0x1000,4),0)
    assert.equal(vm.virtualAlloc(0,0xffffffff,0x1000,4),0)
    assert.equal(last,8)
    assert.deepEqual(pages(),[1,1,1])
    assert.equal(released,0)
    assert.equal(vm.virtualFree(base+0x1fff,2,0x4000),1)
    assert.deepEqual(pages(),[1,0,0])
    assert.equal(vm.virtualFree(base,0,0x4000),1)
    assert.deepEqual(pages(),[0,0,0])
    assert.equal(vm.virtualFree(base,0,0x8000),1)
    assert.equal(released,1)
    assert.equal(vm.regions.size,0)
}

{
    const memory=new Uint8Array(100).fill(0xcc)
    memory.set(Array.from({length:16},(_,i)=>i),1)
    for(const args of [[1,22,38],[1,22,-1],[85,22,39],[1,23,39],[0,22,39]]){
        assert.equal(coreGuidString(memory,...args),0)
        assert(memory.subarray(17).every(v=>v===0xcc))
    }
    assert.equal(coreGuidString(memory,1,22,39),39)
    assert.equal(Buffer.from(memory.subarray(22)).toString('utf16le'),'{03020100-0504-0706-0809-0A0B0C0D0E0F}\0')
}

import {coreFindData,corePathResult} from '../web/win32.mjs'
{
    const raw=new Uint8Array(640).fill(0xcc),v=new DataView(raw.buffer,8,608)
    const item={name:'Archive.bin',attr:32,size:2**32+15,modified:0}
    for(const wide of [false,true]){
        raw.fill(0xcc)
        const n=wide?592:320
        assert.equal(coreFindData(v,609-n,wide,item),998)
        assert.equal(coreFindData(v,4,wide,{...item,name:'a'.repeat(260)}),206)
        assert(raw.every(x=>x===0xcc))
        assert.equal(coreFindData(v,4,wide,item),0)
        assert.equal(v.getUint32(32,true),1)
        assert.equal(v.getUint32(36,true),15)
        assert.equal(v.getBigUint64(24,true),coreFileTime(0))
        assert.equal(v.getUint8(4+n),0xcc)
        assert.equal(v.getUint8(48),65)
        assert.equal(v.getUint8(48+(wide?2:1)*11),0)
        raw.fill(0xcc)
        const path='D:/é/a',len=wide?6:7,fail=code=>error=code
        assert.equal(corePathResult(v,path,20,len,wide,4,fail),len+1)
        assert.equal(corePathResult(v,path,20,len+1,wide,605,fail),0)
        assert.equal(error,998)
        assert(raw.every(x=>x===0xcc))
        assert.equal(corePathResult(v,path,20,len+1,wide,4,fail),len)
        assert.equal(v.getUint32(4,true),wide?30:26)
        assert.equal(v.getUint8(v.getUint32(4,true)),97)
    }
    const semaphore={kind:'CreateSemaphoreA',count:1,max:3}
    assert.equal(coreReleaseSemaphore(semaphore,1,605,v),998)
    assert.equal(semaphore.count,1)
    assert.equal(coreReleaseSemaphore(semaphore,2,604,v),0)
    assert.equal(v.getUint32(604,true),1)
    assert.equal(semaphore.count,3)
    guest.fill(0xee)
    for(const args of [[30,8,4],[4,8,30],[4,31,8]]){
        assert.equal(coreRegString(bytes,...args,io),998)
        assert(guest.every(x=>x===0xee))
    }
}

import {coreMixerUnavailable} from '../web/win32.mjs'
{
    const data=new Uint8Array(128).fill(77)
    const mixer=(api,id,out,flags)=>coreMixerUnavailable('mixer'+api,data,id,out,flags)
    assert.equal(mixer('Open',0,4,0),6)
    assert.equal(mixer('Open',1,4,0),2)
    assert.equal(mixer('Open',0,4,0x10000),6)
    assert.equal(mixer('Open',0,4,0x20000),10)
    assert.equal(mixer('Open',0,125,0),11)
    assert.equal(mixer('GetDevCapsA',1,80,128),2)
    assert.equal(mixer('GetDevCapsA',1,81,48),11)
    for(const [api,limit] of [['GetLineInfoA',4],['GetLineControlsA',2],
                              ['GetControlDetailsA',1],['SetControlDetails',1]]){
        for(const kind of [0,1,2,3,4,5]){
            assert.equal(mixer(api,1,4,kind<<28|limit),2)
            assert.equal(mixer(api,1,4,kind<<28|0x80000000),kind===5?10:5)
        }
        assert.equal(mixer(api,0,4,0x60000000),10)
        assert.equal(mixer(api,0,4,limit+1),10)
        assert.equal(mixer(api,0,0,0),11)
    }
    assert(data.every(v=>v===77))
}

{
    const {coreFileChange}=await import('../web/win32.mjs')
    const a='D:/guest/a',b='D:/guest/b',c='D:/guest/c'
    const files=new Map([[a,{}],[b,{}]])
    const commits=[]
    const volume={stat:path=>files.get(path),dir:path=>path==='D:/guest/',
        locked:()=>false,commit(...args){commits.push(args);return 0}}
    const change=(op,to,exclusive=false)=>coreFileChange(op,a,to,exclusive,volume)
    assert.equal(change('move',b),183)
    assert.equal(change('copy',b,true),80)
    assert.equal(change('copy',a),32)
    assert.equal(change('move','D:/missing/c'),3)
    assert.equal(change('copy','D:/guest/*.bin'),123)
    assert.equal(change('move',''),2)
    assert.equal(change('invalid',b),87)
    volume.locked=(_,reading)=>!reading
    assert.equal(change('delete'),32)
    assert.equal(change('copy',b),32)
    assert.deepEqual(commits,[])
    assert.equal(change('copy',c),0)
    volume.locked=()=>false
    assert.equal(change('move',c),0)
    assert.equal(change('delete'),0)
    assert.deepEqual(commits,[['copy',a,c],['move',a,c],['delete',a,undefined]])
}

import {coreInterlocked} from '../web/win32.mjs'
for(const BufferType of [ArrayBuffer,SharedArrayBuffer]){
    const storage=new BufferType(32),guest=new Uint8Array(storage,8,12)
    const view=new DataView(storage)
    const op=(name,...args)=>coreInterlocked(guest,'Interlocked'+name,8,...args)
    new Uint8Array(storage).fill(0xcc)
    for(const x of [0,1,0x7fffffff,0x80000000,0xffffffff]){
        view.setUint32(16,x,true)
        const check=(result,expected,after)=>{
            assert.equal(result,expected>>>0)
            assert.equal(view.getUint32(16,true),after>>>0)
            assert.equal(view.getUint32(12,true),0xcccccccc)
            assert.equal(view.getUint32(20,true),0xcccccccc)
        }
        check(op('Increment'),x+1,x+1)
        check(op('Decrement'),x,x)
        check(op('Exchange',~x),x,~x)
        check(op('CompareExchange',7,x),~x,~x)
        check(op('CompareExchange',7,~x),~x,7)
        check(op('ExchangeAdd',x),7,7+x)
    }
    const before=Array.from(new Uint8Array(storage))
    for(const p of [-4,0,1,6,9,12,0xffffffff])
        assert.throws(()=>coreInterlocked(guest,'InterlockedIncrement',p),RangeError)
    assert.throws(()=>op('Unknown'),TypeError)
    assert.deepEqual(Array.from(new Uint8Array(storage)),before)
}

// Exercise non-zero view offsets and the shared backing used by Wasm workers.
import {coreConvertText,coreSingleBytePage} from '../web/win32.mjs'
for(const Memory of [ArrayBuffer,SharedArrayBuffer]){
    const view=new DataView(new Memory(2048),13,2000)
    const bytes=new Uint8Array(view.buffer,view.byteOffset,view.byteLength)
    let error
    function convert(toBytes,page,flags,p,n,q,size,fallback=0,used=0){
        error=0
        const count=coreConvertText(view,toBytes,page,flags,p,n,q,size,fallback,used,e=>error=e)
        return [count,error]
    }
    for(const [page,first,last] of [[1252,0x20ac,0xff],[437,0xc7,0xa0],[1,0xc7,0xa0],[0,0x20ac,0xff]]){
        for(let i=0;i<256;i++)bytes[1+i]=i
        bytes.fill(0xcc,300,1200)
        assert.deepEqual(convert(false,page,0,1,256,300,256),[256,0])
        assert.equal(view.getUint16(300+256,true),first)
        assert.equal(view.getUint16(300+510,true),last)
        assert.equal(bytes[812],0xcc)
        assert.deepEqual(convert(true,page,0,300,256,850,256,0,1200),[256,0])
        assert.equal(view.getUint32(1200,true),0)
        assert.deepEqual(bytes.slice(850,1106),bytes.slice(1,257))
        assert.equal(bytes[1106],0xcc)
    }
    assert.equal(coreSingleBytePage(1252)[0],"€")
    assert.equal(coreSingleBytePage(65001),null)
    for(const [cp,encoded] of [[1252,233],[437,130],[850,130]]){
        const units=[101,0x301,66,0x301,0]
        units.forEach((c,i)=>view.setUint16(300+2*i,c,true))
        bytes.fill(0xcc,99,106)
        bytes[93]=33
        assert.deepEqual(convert(true,cp,0x220,300,-1,0,0,93,1200),[4,0])
        assert.equal(view.getUint32(1200,true),1)
        assert.deepEqual(convert(true,cp,0x200,300,-1,100,3,93,1200),[0,122])
        assert(bytes.slice(99,106).every(v=>v===0xcc))
        assert.deepEqual(convert(true,cp,0x620,300,-1,100,4,93,1200),[4,0])
        assert.deepEqual([...bytes.slice(99,105)],[204,encoded,66,33,0,204])
        assert.deepEqual(convert(true,cp,0x220,300,2,100,1,0,1200),[1,0])
        assert.equal(view.getUint32(1200,true),0)
        assert.deepEqual(convert(true,cp,0x20,300,2,100,1),[0,1004])
    }
    assert.deepEqual(convert(true,65001,0x220,300,1,100,1),[0,1004])
    assert.deepEqual(convert(false,1252,0x220,1,1,300,1),[0,1004])
    bytes.set([0xef,0xbb,0xbf,65,0,66],1)
    assert.deepEqual(convert(false,65001,0,1,-1,0,0),[3,0])
    assert.deepEqual(convert(false,65001,0,1,6,300,4),[4,0])
    assert.deepEqual([300,302,304,306].map(i=>view.getUint16(i,true)),[0xfeff,65,0,66])
    bytes.fill(0xdd,100,110)
    assert.deepEqual(convert(true,65001,0,300,-1,100,4),[0,122])
    assert(bytes.slice(100,110).every(v=>v===0xdd))
    assert.deepEqual(convert(true,65001,0,300,-1,100,5),[5,0])
    assert.deepEqual(bytes.slice(100,105),bytes.slice(1,6))
    view.setUint16(300,0xd800,true)
    assert.deepEqual(convert(true,65001,128,300,1,100,3),[0,1113])
    assert.deepEqual(convert(true,65001,0,300,1,100,3),[3,0])
    assert.deepEqual([...bytes.slice(100,103)],[239,191,189])
    bytes.set([0xc0,0xaf],1)
    assert.deepEqual(convert(false,65001,8,1,2,300,4),[0,1113])
    assert.deepEqual(convert(false,65001,0,1,2,300,4),[2,0])
    assert.equal(view.getUint16(300,true),0xfffd)
    assert.deepEqual(convert(true,1252,0,300,1,100,1,0,1200),[1,0])
    assert.equal(bytes[100],63)
    assert.equal(view.getUint32(1200,true),1)
    bytes[1999]=1
    assert.deepEqual(convert(false,0,0,1999,-1,300,4),[0,998])
    assert.deepEqual(convert(false,0,0,1,1,1999,1),[0,998])
    assert.deepEqual(convert(true,0,0,300,1,100,1,0,1999),[0,998])
    for(const [p,n,q,size] of [[0,1,300,1],[1,0,300,1],[1,-2,300,1],[1,1,1,1],[1,1,0,1],[1,1,300,-1]])
        assert.deepEqual(convert(false,0,0,p,n,q,size),[0,87])
    assert.deepEqual(convert(false,99999,0,1,1,300,1),[0,87])
}

import {coreGdi} from '../web/win32.mjs'
{
    const guest=new Uint8Array(new ArrayBuffer(32768),13,32000)
    const view=new DataView(guest.buffer,guest.byteOffset,guest.length)
    const put=(p,n)=>view.setUint32(p,n,true)
    const info=512,out=640,bad=guest.length-3
    let serial=100,mode='oom'
    const released=[]
    function allocate(n){
        assert.equal(n,4095+48)
        if(mode==='oom')throw Error('heap exhausted '+n)
        if(mode==='null')return 0
        if(mode==='corrupt')throw Error('corrupt heap')
        if(mode==='short')return bad
        return 4112
    }
    function load(handles){
        return coreGdi(guest,handles,()=>serial++,allocate,base=>released.push(base))
    }
    const handles=new Map(),g=load(handles)
    const dc=g.createDC(0),old=g.current(dc,7)
    const size=handles.size
    put(info,40);put(info+4,5);put(info+8,-3);put(info+12,1|(24<<16))
    put(out,123)
    const make=()=>g.section(dc,info,0,out,0,0)
    for(mode of ['oom','null','short']){
        assert.equal(make(),0)
        assert.equal(handles.size,size)
        assert.equal(view.getUint32(out,true),123)
    }
    assert.deepEqual(released,[bad])
    mode='corrupt'
    assert.throws(make,/corrupt heap/)
    mode='ok'
    for(const [offset,value] of [[0,39],[4,-5],[8,0],[8,0x80000000],[12,1|(8<<16)],[16,1]]){
        const saved=view.getUint32(info+offset,true)
        put(info+offset,value)
        assert.equal(make(),0)
        put(info+offset,saved)
    }
    const bitmap=make()
    assert.equal(view.getUint32(out,true),8192)
    assert.equal(g.select(dc,bitmap),old)
    assert.equal(g.select(dc,bitmap),bitmap)
    const font=g.createFont(info,true)
    assert(g.select(dc,font))
    const snapshot=structuredClone(handles)
    const resumed=load(snapshot)
    assert.equal(resumed.current(dc,7),bitmap)
    assert.equal(resumed.current(dc,6),font)
    assert.equal(resumed.remove(bitmap),0)
    assert.equal(resumed.describe(bitmap,84,bad,false),0)
    assert.equal(resumed.describe(bitmap,84,out,false),84)
    assert.equal(view.getUint32(out+20,true),8192)
    assert.equal(resumed.deleteDC(dc),1)
    assert.equal(resumed.remove(bitmap),1)
    assert.equal(resumed.remove(bitmap),0)
    assert.equal(resumed.remove(font),1)
    assert.deepEqual(released,[bad,4112])
    assert.equal(g.current(dc,7),bitmap)
}

import {coreGuestString,coreTempFile,coreTempPath,coreExpandEnvironment} from '../web/win32.mjs'
{
    const env={USERPROFILE:'C:\\User'}
    const variable=name=>env[name]
    assert.equal(coreTempPath(()=>undefined),'C:\\WINDOWS\\')
    assert.equal(coreTempPath(variable),'C:\\User\\')
    env.TEMP='C:\\Temp\\'
    assert.equal(coreTempPath(variable),env.TEMP)
    env.TMP='D:\\'
    assert.equal(coreTempPath(variable),env.TMP)
    for(const Memory of [ArrayBuffer,SharedArrayBuffer]){
        const guest=new Uint8Array(new Memory(600),7,576),view=new DataView(guest.buffer,7,576)
        let code,creates=0
        const error=e=>code=e
        const make=(path,prefix,out,id=0)=>coreTempFile(view,path,prefix,id,out,true,()=>false,
            ()=>{creates++;return true},error)
        assert.equal(make('a'.repeat(247),'ab',8),0);assert.equal(code,111)
        assert.equal(make('D:\\','a/b',8),0);assert.equal(code,123)
        assert.equal(make('D:\\','aa',8),0);assert.equal(code,3)
        assert.equal(make('D:\\','雪花山水',9,0x10000),0x10000)
        assert.equal(coreGuestString(guest,9,true),'D:\\雪花山0.tmp')
        assert.equal(creates,0)
        guest.fill(255)
        assert.equal(coreGuestString(guest,573,true),null)
        assert.equal(coreGuestString(guest,574),null)
        assert.equal(coreGuestString(guest,0),null)
        const expand=(src,fn)=>coreExpandEnvironment(view,src,1,575,fn,error)
        assert.equal(expand('%a%%b%',name=>name==='a'?'%b%':''),4)
        assert.equal(coreGuestString(guest,1),'%b%')
        assert.equal(expand('%a%',()=> 'a'.repeat(32767)),0);assert.equal(code,206)
    }
}

import {coreClipboard} from '../web/win32.mjs'
{
    const guest=new Uint8Array(256).fill(123),released=[]
    let id=1,last=111,next=16
    const clip=coreClipboard(guest,{alloc(n){if(n>256-next)return 0;next+=n;return next-n},
        release:p=>released.push(p)},()=>id,code=>last=code)
    const call=clip.invoke
    assert.equal(call('GlobalAlloc',2,0),0);assert.equal(last,87)
    assert.equal(call('GlobalAlloc',2,255),0);assert.equal(last,8)
    const fixed=call('GlobalAlloc',0x40,4)
    assert.equal(fixed,16);assert.equal(call('GlobalLock',fixed),fixed)
    assert.equal(call('GlobalUnlock',fixed),1)
    const first=call('GlobalAlloc',2,16),second=call('GlobalAlloc',66,16)
    assert.equal(call('OpenClipboard',0),1);assert.equal(call('EmptyClipboard'),1)
    assert.equal(call('SetClipboardData',1,first),0)
    assert.equal(call('CloseClipboard'),1)
    assert.equal(call('OpenClipboard',42),1);assert.equal(call('EmptyClipboard'),1)
    assert.equal(call('SetClipboardData',1,fixed),0)
    assert.equal(call('SetClipboardData',1,first),first)
    assert.equal(call('SetClipboardData',1,first),first)
    assert.equal(call('GlobalFree',first),first);assert.equal(last,6)
    assert.equal(call('SetClipboardData',1,second),second)
    assert.deepEqual(released,[20])
    const copy=structuredClone(clip.state)
    clip.state.clear()
    for(const [k,v] of copy)clip.state.set(k,v)
    id=2
    for(const api of ['GetClipboardData','CloseClipboard','EmptyClipboard','OpenClipboard'])
        assert.equal(call(api,1),0)
    assert.equal(call('IsClipboardFormatAvailable',1),1)
    clip.exit(2);assert.equal(call('OpenClipboard',44),0)
    clip.exit(1);assert.equal(call('OpenClipboard',44),1)
    assert.equal(call('GetClipboardData',1),second)
    assert.equal(call('EmptyClipboard'),1);assert.equal(call('CloseClipboard'),1)
    assert.equal(call('GlobalFree',fixed),0)
    assert.equal(call('GlobalUnlock',fixed),0);assert.equal(last,6)
    assert.deepEqual(released,[20,36,16])
    assert.equal(clip.state.size,1)
}

import {coreUserRegistry} from '../web/win32.mjs'
for(const BufferType of [ArrayBuffer,SharedArrayBuffer]){
    const guest=new Uint8Array(new BufferType(0x40000)),view=new DataView(guest.buffer)
    const put=(p,v)=>view.setUint32(p,v,true),get=p=>view.getUint32(p,true)
    const handles=new Map(),root=0x80000001
    let id=1
    const registry=()=>coreUserRegistry(guest,{handles,next:()=>id++,put,get})
    const reg=registry()
    assert.equal(reg.open(root,0,3,4),0)
    assert.equal(get(4),root)
    assert.equal(handles.size,0)
    guest.set(Buffer.from('Test\\Child\0'),16)
    assert.equal(reg.open(root,16,3,4,true,8),0)
    const key=get(4)
    assert.equal(reg.set(key,0,0,3,0,0),0)
    assert.equal(reg.set(key,0,1,3,0,0),87)
    assert.equal(reg.query(key,0,0,8,0,12),0)
    assert.equal(get(12),0)
    assert.equal(reg.set(key,0,0,1,16,4),0)
    const restored=registry()
    for(const [path,values] of deserialize(serialize(reg.keys)))restored.keys.set(path,values)
    assert.equal(reg.set(key,0,0,4,16,4),0)
    assert.equal(restored.query(key,0,0,8,32,0),87)
    put(12,5)
    assert.equal(restored.query(key,0,0,8,32,12),0)
    assert.equal(get(8),1)
    assert.deepEqual([...guest.slice(32,37)],[84,101,115,116,0])
    assert.equal(restored.open(root,16,2,4),0)
    assert.equal(restored.query(get(4),0,0,8,32,12),5)
    assert.equal(restored.set(key,guest.length,0,1,16,4),998)
    assert.equal(restored.open(root,guest.length,1,4),998)
    assert.equal(restored.close(key),0)
    assert.equal(restored.close(key),6)
    const vm=coreMemory(guest,{alloc:()=>32,release:()=>{}},()=>assert.fail())
    const base=vm.virtualAlloc(0,8192,0x3000,4)
    for(const [access,read,write] of [[1,1,1],[2,0,1],[4,0,0],[16,1,1],[32,0,1],[64,0,0]]){
        assert.equal(vm.virtualProtect(base+4096,1,access,4),1)
        assert.equal(vm.badPointer(base,4096,true),0)
        assert.equal(vm.badPointer(base,4097,false),read)
        assert.equal(vm.badPointer(base,4097,true),write)
    }
}

import {coreWindowInfo,coreKeyBatch} from '../web/win32.mjs'
for(const BufferType of [ArrayBuffer,SharedArrayBuffer]){
    const view=new DataView(new BufferType(128))
    let code
    const error=n=>code=n
    const win={width:300,height:200,clientHeight:176,x:-5,y:-3,visible:true,atom:9}
    view.setUint32(68,60,true)
    assert.equal(coreWindowInfo(view,68,win,true,error),1)
    assert.equal(view.getInt32(72,true),-5)
    assert.equal(view.getInt32(92,true),21)
    assert.equal(view.getUint32(112,true),1)
    assert.equal(view.getUint16(124,true),9)
    assert.equal(coreWindowInfo(view,69,win,true,error),0)
    assert.equal(code,998)
    const delivered=[]
    const batch=count=>coreKeyBatch(view,count,4,28,(vk,scan,flags)=>({vk,scan,flags}),e=>delivered.push(e),error)
    view.setUint32(4,1,true)
    view.setUint16(8,65,true)
    view.setUint32(32,1,true)
    view.setUint16(38,30,true)
    view.setUint32(40,4,true)
    assert.equal(batch(2),0)
    assert.equal(code,87)
    assert.equal(batch(0xffffffff),0)
    assert.equal(code,998)
    assert.equal(delivered.length,0)
    view.setUint32(40,10,true)
    assert.equal(batch(2),2)
    assert.deepEqual(delivered,[{vk:65,scan:0,flags:0},{vk:0,scan:30,flags:10}])
}

// A failed read must leave neither a reservation nor an orphaned view.
{
    const guest=new Uint8Array(0x50000)
    let exhausted=true,live=false,last,mode
    const vm=coreMemory(guest,{
        alloc(){if(exhausted)throw Error('heap exhausted');assert(!live);live=true;return 16},
        release(p){assert(live);assert.equal(p,16);live=false}
    },code=>last=code)
    const file={size:2**32+3},handles=new Map([[1,{f:file,pos:7,access:1}]])
    const fs={readInto(cursor,n,dest,at){
        assert.equal(cursor.pos,2**32)
        assert.equal(n,3)
        if(mode==='short')return n-1
        if(mode==='error')throw {win32Error:8}
        if(mode==='unexpected')throw Error('unexpected read')
        dest.set([1,2,3],at)
        return n
    }}
    const views=vm.fileMappings(handles,()=>2,fs)
    const id=views.create(1,0,2,1,3,0),map=()=>views.map(id,4,1,0,0)
    assert.equal(id,2)
    for(const [how,code] of [['oom',8],['short',30],['error',8],['unexpected',0]]){
        mode=how
        last=0
        if(code)assert.equal(map(),0)
        else assert.throws(map,/unexpected read/)
        assert.equal(last,code)
        assert(!live)
        assert.equal(vm.regions.size,0)
        exhausted=false
    }
    mode='ok'
    guest.fill(0xcc)
    const base=map()
    assert.equal(base,65536)
    assert.deepEqual([...guest.slice(base,base+4)],[1,2,3,0])
    assert.equal(handles.get(1).pos,7)
    assert.equal(vm.virtualFree(base,0,0x8000),0)
    assert.equal(vm.virtualFree(base,4096,0x4000),0)
    assert.equal(vm.virtualProtect(base,1,4,32),0)
    assert.equal(last,5)
    handles.clear()
    const restored=deserialize(serialize({regions:vm.regions,file}))
    vm.regions.set(base,restored.regions.get(base))
    assert(views.active(restored.file))
    assert.equal(views.unmap(base),1)
    assert(!live&&!views.active(restored.file))
    const privateBase=vm.virtualAlloc(0,4096,0x3000,4)
    assert.equal(views.unmap(privateBase),0)
    assert.equal(vm.virtualFree(privateBase,0,0x8000),1)
}

import {coreConsole} from '../web/console.mjs'
{
    const bytes=new Uint8Array(512),view=new DataView(bytes.buffer),table=new Map()
    let serial=1,last,pending
    const terminal=coreConsole(bytes,table,()=>serial++,code=>last=code,(poll,timeout,value,external)=>{
        assert(external&&timeout===0xffffffff);pending=poll
    })
    assert.equal(terminal.attach(),1)
    const input=terminal.standard(-10),out=terminal.standard(-11),err=terminal.standard(-12)
    const state=()=>table.get(out).state
    const screen=(api,b,c)=>terminal.screen('SetConsole'+api,out,b,c)
    view.setInt16(12,3,true)
    view.setInt16(14,1,true)
    assert.equal(screen('WindowInfo',1,8),1)
    assert.equal(screen('ScreenBufferSize',4|(2<<16)),1)
    assert.equal(screen('ScreenBufferSize',32767|(32767<<16)),0)
    assert.equal(last,8)
    assert.equal(terminal.mode(err,0,false),1)
    assert.equal(terminal.mode(out,16,true),1)
    assert.equal(view.getUint32(16,true),0)
    bytes.set([65,10,66,67,68],32)
    assert.equal(terminal.write(err,32,5,64,0),1)
    assert.deepEqual([...state().cells],[65,10,66,68,32,32,32,32])
    assert.equal(terminal.write(out,32,5,64,1),0)
    assert.equal(last,50)
    assert.equal(terminal.write(out,510,3,64,0),0)
    assert.equal(last,998)
    terminal.key({type:'keydown',keyCode:13},28)
    terminal.key({type:'keyup',keyCode:13},28)
    const snapshot=deserialize(serialize(table))
    table.clear()
    for(const [id,h] of snapshot)table.set(id,h)
    assert.equal(state(),table.get(err).state)
    assert.equal(state(),table.get('console'))
    assert.equal(terminal.read(input,128,1,64),1)
    assert.equal(view.getUint32(132,true),1)
    assert.equal(view.getUint32(140,true),28|(13<<16))
    assert.equal(terminal.read(input,128,1,64),1)
    assert.equal(view.getUint32(132,true),0)
    assert.equal(terminal.read(input,128,1,64),0)
    assert.equal(pending(),undefined)
    assert.equal(terminal.detach(),1)
    assert.equal(table.size,0)
    assert.equal(terminal.attach(),1)
    assert.deepEqual(pending(),{lastError:6,value:0})
    assert.equal(terminal.detach(),1)
}

import {readFileSync} from 'node:fs'
import {coreLocaleInfo} from '../web/locale.mjs'
{
    const header=readFileSync(new URL('../runtime/nls_locale.hpp',import.meta.url),'utf8')
    const fields=[...header.matchAll(/\{(0x[0-9a-f]+),(\d+),"([^"]*)","([^"]*)"\}/g)]
    assert.equal(new Set(fields.map(r=>r[1])).size,41)
    const view=new DataView(new ArrayBuffer(96))
    let last
    for(const [,key,radix,us,gb] of fields)for(const id of [0x409,0x809]){
        const text=(id===0x409?us:gb).replace('\\xa3','£')
        const info=(type,n)=>coreLocaleInfo(view,id,type,5,n,e=>last=e)
        const need=text.length+1
        assert.equal(info(+key,0),need)
        if(need>1){
            assert.equal(info(+key,need-1),0)
            assert.equal(last,122)
        }
        assert.equal(info(+key,need),need)
        assert.equal(Buffer.from(view.buffer,5,need).toString('latin1'),text+'\0')
        if(+radix){
            assert.equal(info(+key|0x20000000,4),4)
            assert.equal(view.getUint32(5,true),parseInt(text,+radix))
        }else{
            assert.equal(info(+key|0x20000000,4),0)
            assert.equal(last,1004)
        }
    }
}

import {coreProcessError,coreProcessStatus,coreMessageChoice} from '../web/win32.mjs'
{
    const table=new Map([[2,{process:1}],[3,{kind:'thread'}],[4,{process:1,access:1}]])
    const bytes=new Uint8Array(24).fill(0xcc),view=new DataView(bytes.buffer,8,8)
    let last
    const query=(id,p)=>coreProcessStatus(table,view,id,p,code=>last=code)
    assert.equal(query(3,4),0)
    assert.equal(last,6)
    assert.equal(query(4,4),0)
    assert.equal(last,5)
    assert.equal(query(2,5),0)
    assert.equal(last,998)
    assert(bytes.every(x=>x===0xcc))
    assert.equal(query(2,4),1)
    assert.equal(view.getUint32(4,true),259)
    assert(bytes.slice(16).every(x=>x===0xcc))
    assert.equal(coreProcessError(table,4,1),0)
    assert.equal(coreProcessError(table,0xffffffff,1),0)
    assert.equal(coreMessageChoice(0x102),4)
    assert.equal(coreMessageChoice(0x206),11)
    assert.equal(coreMessageChoice(0x304),6)
    assert.equal(coreMessageChoice(15),1)
}

import {corePeResources} from '../web/pe_resources.mjs'
{
    const view=new DataView(new ArrayBuffer(0x40000)),base=0x10000
    const words=JSON.parse(readFileSync(new URL('./pe_image.json',import.meta.url)))
    for(const [off,v] of words)view.setUint32(base+off,v,true)
    let last, image={base,size:4096,rva:512,bytes:256}
    const ansi=Array.from({length:128},(_,i)=>String.fromCharCode(i+128)).join('')
    const lookup=corePeResources(view,()=>image,ansi,code=>last=code)
    const find=lang=>lookup('FindResourceW',0,1,16,lang)
    assert.equal(find(),base+672)
    assert.equal(find(2057),base+688)
    assert.equal(find(1041),0)
    assert.equal(last,1815)
    const name=0x30000,type=name+48,mem=new Uint8Array(view.buffer)
    for(const [suffix,enc] of [['A','latin1'],['W','utf16le']]){
        mem.set(Buffer.from('Émap\0',enc),name)
        mem.set(Buffer.from('src\0',enc),type)
        assert.equal(lookup('FindResource'+suffix,0,name,type),base+656)
    }
    assert.equal(lookup('SizeofResource',0,base+656),3)
    const data=lookup('LoadResource',0,base+656)
    assert.equal(data,base+1024)
    assert.equal(lookup('FreeResource',data),0)
    assert.equal(lookup('LockResource',data),data)
    for(const off of [524,528,532,588,636,672,676,704]){
        const old=view.getUint32(base+off,true)
        view.setUint32(base+off,0xffffffff,true)
        assert.equal(find(),0,'offset '+off)
        assert.equal(last,1812)
        view.setUint32(base+off,old,true)
    }
    image.bytes=4096
    assert.equal(find(),0)
    assert.equal(last,1812)
    image=null
    assert.equal(find(),0)
    assert.equal(last,126)
    assert.equal(lookup('LockResource',data),0)
    assert.equal(last,1812)
}

import {coreOverlappedResult} from '../web/win32.mjs'
{
    const guest=new Uint8Array(128),view=new DataView(guest.buffer)
    const file={f:{size:8},pos:2,overlapped:true},request=32,out=8
    const event={kind:'CreateEventA',signaled:false},handles=new Map([[9,event]])
    const put=(p,v)=>view.setUint32(p,v,true),get=p=>view.getUint32(p,true)
    let notifications=0,code
    const error=n=>code=n
    const fs={readInto(h,n,dest,p){
        assert.equal(h.pos,0x100000004)
        dest[p]=73
        h.pos++
        return 1
    },write(){throw Object.assign(Error('full'),{win32Error:112})}}
    const context={guest,view,fs,handles,error,notify(h){
        assert.equal(h,event)
        assert(h.signaled)
        assert.equal(file.pos,2)
        assert.equal(get(request),0)
        assert.equal(get(request+4),1)
        notifications++
    }}
    put(request+8,4);put(request+12,1);put(request+16,9)
    assert.equal(coreTransfer(file,80,3,0,request,false,context),1)
    assert.equal(guest[80],73)
    assert.equal(coreOverlappedResult(file,request,out,true,view,error),1)
    assert.equal(get(out),1)
    assert.equal(coreTransfer(file,80,3,0,request,true,context),0)
    assert.equal(code,112)
    assert.equal(file.pos,2)
    assert.equal(notifications,1)
    assert.equal(coreOverlappedResult(file,request,out,false,view,error),0)
    assert.equal(get(out),0)
}

// Every printable glyph should match its extracted bitmap on both DIB layouts.
{
    const guest=new Uint8Array(new ArrayBuffer(32768),9,32000)
    const view=new DataView(guest.buffer,guest.byteOffset,guest.length)
    const put=(p,x)=>view.setUint32(p,x,true)
    const get=p=>view.getUint32(p,true)
    const mat=128,gm=160,out=256,info=512,src=640,rect=688
    put(mat,65536);put(mat+12,65536)
    for(const [height,bpp] of [[8,24],[-8,32]]){
        const handles=new Map()
        let serial=1
        const load=map=>coreGdi(guest,map,()=>serial++,()=>4096,()=>{})
        const g=load(handles),h=g.createDC(0)
        guest.fill(0,info,info+92)
        put(info,-8);put(info+4,6)
        const font=g.createFont(info,false)
        assert(g.select(h,font))
        put(info,40);put(info+4,6);put(info+8,height);put(info+12,1|(bpp<<16))
        const bitmap=g.section(h,info,0,out,0,0),bits=get(out)
        assert(bitmap&&g.select(h,bitmap))
        const resumed=load(structuredClone(handles))
        const stride=height>0?20:24
        const on=(x,y)=>guest[bits+(height<0?y:7-y)*stride+x*bpp/8]===0
        for(let ch=32;ch<=126;ch++){
            guest[src]=ch
            assert.equal(resumed.outline(h,ch,1,gm,28,out,mat),ch===32?0:28)
            guest.fill(0xcc,bits,bits+stride*8)
            assert.equal(resumed.drawText(h,0,0,0,0,src,1,0,false),1)
            let pixels=0
            for(let y=0;y<8;y++)for(let x=0;x<6;x++){
                const ink=ch!==32&&y<7&&!!(guest[out+y*4]&(128>>x))
                assert.equal(on(x,y),ink,[ch,x,y].join('/'))
                pixels+=+ink
            }
            assert.equal(pixels>0,ch!==32)
            if(height>0)for(let y=0;y<8;y++)assert.equal(guest[bits+stride*y+18],0xcc)
        }
        assert.equal(resumed.outline(h,0x6771,1,gm,28,out,mat),28)
        const missing=guest.slice(out,out+28)
        resumed.outline(h,63,1,gm,28,out,mat)
        assert.deepEqual(missing,guest.slice(out,out+28))
        put(rect,0);put(rect+4,0);put(rect+8,6);put(rect+12,8)
        assert.equal(resumed.drawText(h,0,0,2,rect,0,0,0,true),1)
        assert(!on(0,0))
        put(src,65)
        assert.equal(resumed.drawText(h,0,0,16,0,src,1,0,true),1)
        assert(on(1,0))
        const saved=guest.slice(bits,bits+stride*8)
        for(const [flags,p,n] of [[0,guest.length-1,1],[0,src,8193],[0x80000000,src,1]]){
            assert.equal(resumed.drawText(h,0,0,flags,0,p,n,0,true),0)
            assert.deepEqual(guest.slice(bits,bits+stride*8),saved)
        }
        assert.equal(resumed.change(h,'mapMode',2),1)
        assert.equal(resumed.metrics(h,out,true),0)
        assert.equal(resumed.outline(h,65,1,gm,28,out,mat),0xffffffff)
    }
}

import {coreCrtLocale,coreCompareEnglish} from '../web/locale.mjs'
for(const BufferType of [ArrayBuffer,SharedArrayBuffer]){
    const data=new Uint8Array(new BufferType(128))
    const view=new DataView(data.buffer)
    const page=Array.from({length:128},(_,i)=>String.fromCharCode(i===0x1f?0x178:128+i)).join('')
    const locale=coreCrtLocale(view,page,ch=>ch+1)
    data.set([0xff,0,90],8)
    data.set([0x9f,0,65],16)
    assert.equal(locale.compare(1,0,1,8,3,16,3,1252),2)
    assert.equal(coreCompareEnglish(data,page,0,1,8,3,16,3,assert.fail),3)
    assert.equal(locale.map(1,0,0x200,8,3,32,2,1252),2)
    assert.deepEqual([...data.slice(32,34)],[0x9f,0])
    view.setUint16(40,0xdf,true)
    assert.equal(locale.map(2,0,0x200,40,1,40,1,0),1)
    assert.equal(view.getUint16(40,true),0xdf)
    assert.equal(locale.type(1,40,2,52),1)
    assert.deepEqual([view.getUint16(52,true),view.getUint16(54,true)],[0xe0,1])
    data.fill(97,120)
    assert.equal(locale.map(1,0,0x100,120,-1,32,64,0),0)
    assert.equal(locale.compare(2,0,0,120,-1,8,1,0),0)
    assert.equal(locale.type(1,120,-1,52),0)
}

import {coreDirectoryChanges} from '../web/win32.mjs'
import {waitable,signalMany} from '../web/wait.mjs'
{
    const handles=new Map(),wakes=[]
    let id=0,err
    const watches=coreDirectoryChanges(handles,()=>++id,h=>wakes.push(h),code=>err=code)
    const key=watches.open('d:/mod',0,4,()=>true)
    const h=handles.get(key)
    assert(waitable(h))
    for(const path of ['d:/mods/a','d:/mod/child/a','d:/mod'])watches.change(path,4)
    watches.change('d:/mod/a',1)
    assert.equal(wakes.length,0)
    watches.change('d:/mod/a',4);watches.change('d:/mod/b',4)
    assert.deepEqual(wakes,[h])
    const e={kind:'CreateEventA',manual:false,signaled:true}
    assert.equal(signalMany([e,h],1,true),0)
    assert(!e.signaled&&h.signaled)
    assert.equal(signalMany([e,h],1,false),1)
    assert.equal(watches.reset(key,false),1)
    e.signaled=true
    assert.equal(signalMany([e,h],1,true),undefined)
    assert(e.signaled)
    assert.equal(watches.reset(key,true),1)
    watches.change('d:/mod/a',4)
    assert.equal(wakes.length,1)
    assert.equal(watches.reset(key,false),0)
    assert.equal(err,6)
}

import {coreProcessToken,coreShellFile} from '../web/win32.mjs'
for(const Memory of [ArrayBuffer,SharedArrayBuffer]){
    const view=new DataView(new Memory(512),16,256)
    const put=(p,x)=>view.setUint32(p,x,true),get=p=>view.getUint32(p,true)
    const table=new Map([[1,{process:1,access:1}]])
    let last,next=2
    const token=coreProcessToken(table,()=>next++,view,p=>p===64?'SeBackupPrivilege':'remote',code=>last=code)
    assert.equal(token.open(1,40,4),0)
    assert.equal(last,5)
    assert.equal(token.open(0xffffffff,32,4),1)
    const h=get(4)
    assert.equal(token.lookup(8,64,12),0)
    assert.equal(last,1722)
    assert.equal(token.lookup(0,64,12),1)
    assert.deepEqual([get(12),get(16)],[17,0])
    put(8,0xffffffff)
    assert.equal(token.adjust(h,0,8,0,0,0),0)
    assert.equal(last,998)
    put(8,1)
    assert.equal(token.adjust(h,0,8,4,32,36),0)
    assert.equal(last,5)
    assert.equal(token.adjust(h,0,8,0,0,0),1)
    assert.equal(last,1300)
    assert.equal(coreCloseHandle(table,h,'CloseHandle',assert.fail),true)
    assert.equal(coreCloseHandle(table,h,'CloseHandle',assert.fail),false)
    const base=128
    put(base+4,2);put(base+8,64);put(base+12,96)
    put(base+22,0x12345678)
    const parse=(p,change)=>coreShellFile(view,p,a=>a===64?'abc':'def',change)
    assert.equal(parse(227,assert.fail),87)
    put(104,1)
    assert.equal(parse(base,assert.fail),87)
    put(104,0)
    assert.equal(parse(base,(...args)=>{
        assert.deepEqual(args,['copy','abc','def',1])
        return 32
    }),32)
    assert.equal(get(base+22),0x12345678)
}

import {coreCriticalSection,coreSignalSync,coreModuleDump} from '../web/win32.mjs'
{
    const bytes=new Uint8Array(64).fill(0x55),view=new DataView(bytes.buffer)
    const get=p=>view.getUint32(p,true),put=(p,v)=>view.setUint32(p,v,true)
    const wake=[],threads={id:7,block(fn){this.poll=fn},notify(h){wake.push(h)}}
    const lock=(op,address=40)=>coreCriticalSection(op+'CriticalSection',address,bytes,get,put,threads)
    for(const bad of [0,41,0xfffffff8])assert.throws(()=>lock('Initialize',bad),/invalid/)
    assert(bytes.every(v=>v===0x55))
    lock('Initialize')
    assert.throws(()=>lock('Leave'),/unbalanced/)
    assert.equal(lock('TryEnter'),1)
    assert.equal(lock('Enter'),1)
    threads.id=8
    assert.equal(lock('TryEnter'),0)
    assert.equal(threads.poll,undefined)
    assert.throws(()=>lock('Leave'),/unbalanced/)
    assert.equal(lock('Enter'),0)
    assert.equal(threads.poll(8),undefined)
    threads.id=7
    lock('Leave')
    assert.equal(threads.poll(8),undefined)
    lock('Leave')
    assert.equal(threads.poll(8),1)
    assert.deepEqual([get(44),get(48),get(52)],[0,1,8])
    threads.id=8
    lock('Leave')
    lock('Delete')
    const mutex={kind:'CreateMutexA',owner:7,locked:2}
    const signal=(op,h)=>coreSignalSync(op,h,threads)
    assert.equal(signal('ReleaseMutex',mutex),288)
    assert.equal(signal('SetEvent',mutex),6)
    threads.id=7
    assert.equal(signal('ReleaseMutex',mutex),0)
    assert.equal(wake.length,0)
    assert.equal(signal('ReleaseMutex',mutex),0)
    assert.equal(mutex.owner,0)
    const event={kind:'CreateEventA'}
    assert.equal(signal('SetEvent',event),0)
    assert.equal(signal('ResetEvent',event),0)
    assert.equal(event.signaled,false)
    assert.deepEqual(wake,[mutex,event])
}
{
    const names=['客户.dll','A😀.exe']
    const dump=coreModuleDump(42,names.map((name,i)=>[name,{base:0x10000*(1+i),size:4096}]))
    const word=p=>new DataView(dump.buffer).getUint32(p,true)
    assert.equal(word(word(52)+8),42)
    const list=word(64)
    assert.equal(word(list),2)
    for(const [i,name] of names.entries()){
        const start=word(list+4+108*i+20)
        assert.equal(start%4,0)
        assert.equal(word(start),name.length*2)
        assert.equal(new TextDecoder('utf-16le').decode(dump.slice(start+4,start+6+word(start))),name+'\0')
    }
}

import {coreKernelHandles,coreCleanupThread} from '../web/win32.mjs'
{
    const handles=new Map(),view=new DataView(new ArrayBuffer(280),8,264)
    let serial=20,error=0
    const threads={
        id:7,current:{kind:'thread',id:7},
        create:(entry,arg,size,suspended)=>({kind:'thread',id:8,entry,arg,size,suspended:+suspended}),
        waitMany(objects,all,timeout){
            assert.equal(timeout,0)
            return objects.every(waitable)?signalMany(objects,this.id,all)??258:-1
        }
    }
    const kernel=coreKernelHandles({handles,next:()=>serial++,threads,view,pid:3,error:e=>error=e})
    const task=kernel.create(512,900,44,4,260)
    const current=0xfffffffe,self=0xffffffff
    assert.equal(kernel.priority(self),0x20)
    assert.equal(kernel.priority(self,0x80),1)
    assert.equal(kernel.priority(self,3),0)
    assert.equal(error,87)
    assert.equal(kernel.priority(self),0x80)
    assert.equal(kernel.threadPriority(current,-2),1)
    assert.equal(kernel.threadPriority(task),0)
    assert.equal(kernel.threadPriority(task,15),1)
    assert.equal(kernel.threadPriority(task,14),0)
    assert.equal(error,87)
    assert.equal(kernel.threadPriority(task),15)
    assert.equal(kernel.threadPriority(current),-2)
    assert.throws(()=>kernel.restorePriority(0x20,3))
    assert.throws(()=>kernel.restorePriority(3,0))
    assert.equal(kernel.priority(self),0x80)
    assert.equal(kernel.threadPriority(current),-2)
    kernel.restorePriority()
    assert.equal(kernel.priority(self),0x20)
    assert.equal(kernel.threadPriority(current),0)
    assert.equal(kernel.threadPriority(task),15)
    assert.equal(view.getUint32(260,true),8)
    assert.equal(kernel.resume(task),1)
    assert.equal(kernel.resume(task),0)
    const process=kernel.process(1,1,3)
    assert.equal(kernel.priority(process,0x80),0)
    assert.equal(error,5)
    assert.equal(kernel.threadPriority(process),0x7fffffff)
    assert.equal(error,6)
    assert.equal(kernel.resume(process),-1)
    assert.equal(error,6)
    assert.equal(kernel.process(1,0,2),0)
    assert.equal(error,87)
    const sem=kernel.sync('CreateSemaphoreA','pool',1,2)
    const alias=kernel.sync('CreateSemaphoreA','pool',0,2)
    const event=kernel.sync('CreateEventA','',0,0)
    const pair=(a,b,all=true)=>{
        view.setUint32(256,a,true)
        view.setUint32(260,b,true)
        return kernel.waitMany(2,256,all,0)
    }
    for(const [count,p] of [[0,4],[65,4],[1,0],[2,257]]){
        assert.equal(kernel.waitMany(count,p,true,0),-1)
        assert.equal(error,87)
    }
    assert.equal(pair(sem,sem),-1)
    assert.equal(error,87)
    assert.equal(pair(sem,process),-1)
    assert.equal(error,6)
    assert.equal(pair(sem,alias),258)
    assert.equal(handles.get(sem).count,1)
    assert.equal(pair(event,alias,false),1)
    assert.equal(handles.get(sem).count,0)
    assert.equal(coreReleaseSemaphore(handles.get(sem),2),0)
    assert.equal(pair(sem,alias),0)
    assert.equal(handles.get(sem).count,0)
    const mutex=kernel.sync('CreateMutexA','owner',1,0)
    const other=kernel.sync('CreateMutexA','owner',1,0)
    const released=[],exited=[]
    const prefixes=['ws.hostent.','ws.inet_ntoa.','ws.protoent.','ws.servent.','crt.tm.','crt.asctime.','crt.strerror.']
    prefixes.forEach((name,i)=>{handles.set(name+7,10+i);handles.set(name+8,20+i)})
    coreCleanupThread(handles,7,p=>released.push(p),[{exit:id=>exited.push(id)}])
    assert.deepEqual(exited,[7])
    assert.deepEqual(released,[10,11,12,13,14,15,16])
    prefixes.forEach((name,i)=>{assert(!handles.has(name+7));assert.equal(handles.get(name+8),20+i)})
    assert.equal(signal(handles.get(other),8),128)
    assert.equal(handles.get(mutex).owner,8)
    assert.equal(handles.get(mutex).refs,2)
}

import {coreShareAllowed,coreOpenFile} from '../web/win32.mjs'
import {coreOpenStream} from '../web/crt.mjs'
{
    // Expected categories supplied independently of the access-mask decoder.
    const cases=[[0,0],[0x80,0],[1,1],[0x20,1],[0x20000000,1],[0x80000000,1],
        [2,2],[4,2],[0x40000000,2],[0x10000,4],[0xc0000000,3],[0x10000000,7]]
    const file={size:6},held={f:file},handles=new Map([[1,held],[2,{f:{},access:1,share:0}]])
    for(const [a,x] of cases)for(const [b,y] of cases){
        held.access=a
        for(let s=0;s<8;s++)for(let t=0;t<8;t++){
            held.share=s
            const compatible=!x||!y||((s&y)===y&&(t&x)===x)
            assert.equal(coreShareAllowed(handles,file,b,t),compatible)
        }
    }
    handles.clear()
    let last,serial=20,opens=0
    const fs={stat:()=>file,open(path,mode){
        opens++
        if(mode===2)file.size=0
        return {f:file,pos:0}
    }}
    const ctx={fs,handles,next:()=>serial++,recordings:new Set(),mappings:{active:()=>false},error:n=>last=n}
    const disk=(access,share,mode=3)=>coreOpenFile('a',access,share,mode,0,ctx)
    const stream=mode=>coreOpenStream(fs,'a',mode,0x8000,ctx.recordings,ctx.mappings,ctx.error,
        (f,a,s)=>coreShareAllowed(handles,f,a,s))
    const first=disk(1,1)
    assert.equal(stream('wb'),null)
    assert.equal(last,13)
    assert.equal(file.size,6)
    assert.equal(opens,1)
    const reader=stream('rb')
    assert.equal(reader.f,file)
    handles.set(100,reader)
    assert(coreCloseHandle(handles,first,'CloseHandle',()=>{}))
    assert.equal(disk(2,0,2),-1)
    assert.equal(last,32)
    assert.equal(file.size,6)
    assert.equal(serial,21)
    assert.equal(opens,2)
    assert(coreCloseHandle(handles,100,'fclose',()=>{}))
    assert.equal(disk(2,0,2),21)
    assert.equal(file.size,0)
    assert.equal(last,183)
}

// Shared SetFilePointer sequence. Mode 0 omits the high word, 1 supplies it,
// and 2 places it one byte before the end of guest memory.
{
    const rows=JSON.parse((await import('node:fs')).readFileSync(new URL('seek_cases.json',import.meta.url)))
    for(const Buffer of [ArrayBuffer,SharedArrayBuffer]){
        const file={pos:0,f:{size:65547}},view=new DataView(new Buffer(16))
        for(const [low,mode,high,origin,value,out,code,pos] of rows){
            let last=77
            view.setUint32(8,high,true)
            const ret=coreSetFilePointer(file,low,[0,8,15][mode],origin,view,n=>last=n)
            assert.deepEqual([ret,view.getUint32(8,true),last,file.pos],[value,out,code,pos])
        }
    }
}

import {coreMessageQueue} from '../web/win32.mjs'
{
    const bytes=new Uint8Array(40).fill(0xcc), guest=bytes.subarray(5,36), errors=[]
    const q=coreMessageQueue({getGuest:()=>guest,windowExists:h=>h===9,error:e=>errors.push(e),limit:3})
    const read=()=>Array.from({length:7},(_,i)=>new DataView(bytes.buffer).getUint32(8+4*i,true))
    assert.equal(q.peek(3,0,0,0,0),0)
    assert.equal(q.take(3,0,0,0),null)
    assert.equal(q.post(4,1),0)
    assert.equal(q.post(9,0,42,-1,13,-4,6),1)
    assert.equal(q.post(0,81,8,4,14,5,6),1)
    assert.equal(q.post(0,0x12,5,0,15,0,0),1)
    assert.equal(q.post(9,1),0)
    assert.equal(q.take(4,0,0,0),-1)
    assert.equal(q.take(3,44,0,0),-1)
    assert.equal(q.peek(3,0,0,0,4),0)
    assert.deepEqual(errors,[1400,1816,998,1400,87])
    assert.ok(bytes.every(n=>n===0xcc))
    assert.equal(q.peek(3,0xffffffff,80,81,2),1)
    assert.deepEqual(read(),[0,81,8,4,14,5,6])
    assert.equal(q.size,3)
    assert.equal(q.peek(3,9,0,0,1),1)
    assert.deepEqual(read(),[9,0,42,0xffffffff,13,0xfffffffc,6])
    assert.equal(q.take(3,9,1,3),0)
    assert.deepEqual(read(),[0,0x12,5,0,15,0,0])
    assert.equal(q.take(3,0,0,0),1)
    assert.equal(q.size,0)
    assert.equal(bytes[7],0xcc)
    assert.equal(bytes[36],0xcc)
}
