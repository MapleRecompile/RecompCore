import assert from 'node:assert/strict'
import {coreFileTime,coreSeek32,coreDigit,coreSpace} from '../web/win32.mjs'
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
coreThreadExit(new Map([[1,m]]),1)
assert.equal(signal(m,2),128)
const sem={kind:'CreateSemaphoreA',count:0,max:2}
assert.equal(coreReleaseSemaphore(sem,2),0)
assert.equal(coreReleaseSemaphore(sem,1),298)
assert.equal(signal(sem,1),0)
assert.equal(signal(sem,2),0)
assert.equal(signal(sem,2),undefined)
