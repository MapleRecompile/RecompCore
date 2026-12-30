// A restored process must preserve shared references, not just object values.
import assert from 'node:assert/strict'
import {coreKernelState,guestHeap} from '../web/kernel.mjs'
import {coreKernelHandles,coreCloseHandle,coreThreadExit,CoreTLS} from '../web/win32.mjs'
import {signal} from '../web/wait.mjs'

const memory=new Uint8Array(512),view=new DataView(memory.buffer),teb=32
const state=coreKernelState(view,teb)
const {handles,next,setLastError:error,getLastError:last}=state
const threads={id:1}
const tls=new CoreTLS(()=>threads.id,error)
const kernel=coreKernelHandles({handles,next,threads,view,error})
const close=id=>coreCloseHandle(handles,id,'CloseHandle',()=>assert.fail('file flush'))
const h=kernel.sync('CreateMutexA','one',1)
const alias=kernel.sync('CreateMutexA','one',0)
assert.equal(last(),183)
assert.equal(h,0x200)
assert.notEqual(h,alias)
assert.equal(kernel.sync('CreateEventA','one',0,1),0)
assert.equal(last(),6)
const serial=state.serial
const saved=structuredClone(handles)
assert(close(h))
assert(close(alias))
assert(!close(alias))
handles.clear()
for(const [id,item] of saved)handles.set(id,item)
state.serial=serial
assert.equal(handles.get(h),handles.get(alias))
assert.equal(handles.get(h).refs,2)
assert.equal(signal(handles.get(alias),1),0)
assert.equal(handles.get(h).locked,2)
assert(close(h))
assert.equal(handles.get(alias).refs,1)
assert.equal(signal(handles.get(alias),2),undefined)
coreThreadExit(handles,1)
assert.equal(signal(handles.get(alias),2),128)
assert.equal(signal(handles.get(alias),2),0)
assert(close(alias))
assert.equal(kernel.sync('CreateEventA','one',0,1),serial)
assert.equal(last(),0)

// Use the same TEB offsets as the cooperative scheduler.
const slot=tls.alloc()
error(0xf0000001)
assert.equal(tls.set(slot,10),1)
const old=memory.slice(teb,teb+64)
threads.id=2
memory.fill(0,teb,teb+64)
assert.equal(last(),0)
assert.equal(tls.get(slot),0)
assert.equal(tls.set(slot,20),1)
assert.equal(tls.get(0xffffffff),0)
assert.equal(last(),87)
tls.exit(2)
threads.id=1
memory.set(old,teb)
assert.equal(last(),0xf0000001)
assert.equal(tls.get(slot),10)
assert.equal(last(),0)
threads.id=2
assert.equal(tls.get(slot),0)
const heap=guestHeap(0x9001000,true)
const p=heap.alloc(16)
heap.release(p)
heap.reindex()
assert.equal(heap.alloc(16),p)

for(const save of [true,false]){
    const layout={base:0x1000,gap:0x1100,resume:0x2000}
    const split=guestHeap(0x2200,save,layout)
    assert.equal(split.alloc(0xef),0x1000)
    assert.throws(()=>split.alloc(0x201),/heap exhausted/)
    assert.equal(split.top,0x10f0)
    assert.equal(split.alloc(1),0x10f0)
    assert.equal(split.alloc(0x200),0x2000)
    assert.equal(split.used(),0x300)
    split.release(0x1000)
    split.release(0x10f0)
    split.release(0x2000)
    assert.throws(()=>split.alloc(0x210),/heap exhausted/)
    assert.equal(split.alloc(0x200),0x2000)
    assert.equal(split.alloc(0x100),0x1000)
    for(const bad of [{gap:0xff0},{resume:0x10f0},{base:1},{gap:Infinity}])
        assert.throws(()=>guestHeap(0x2200,save,{...layout,...bad}),RangeError)
}

// Cached error callbacks must follow a switch between resident TEBs.
threads.id=1
error(0xf0000002)
const child=memory.length-56
assert.equal(state.switchTeb(child),teb)
threads.id=3
assert.equal(last(),0)
assert.equal(tls.get(slot),0)
assert.equal(tls.set(slot,30),1)
assert.equal(kernel.sync('CreateSemaphoreA',null,2,1),0)
assert.equal(last(),87)
for(const invalid of [-1,1.25,NaN,child+1,0x100000000]){
    assert.throws(()=>state.switchTeb(invalid),RangeError)
    assert.equal(last(),87)
}
assert.equal(state.switchTeb(teb),child)
threads.id=1
assert.equal(last(),0xf0000002)
assert.equal(tls.get(slot),10)
assert.equal(view.getUint32(child+52,true),87)
assert.equal(state.switchTeb(child),teb)
threads.id=3
assert.equal(tls.get(slot),30)
assert.equal(last(),0)
