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
