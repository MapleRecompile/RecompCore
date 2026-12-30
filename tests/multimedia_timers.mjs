import assert from 'node:assert/strict'
import {coreMultimediaTimers} from '../web/multimedia_timers.mjs'

let clock=0xfffffff0,hook
const calls=[],view=new DataView(new ArrayBuffer(64))
const timers=coreMultimediaTimers({view,span:(p,n)=>p>=4&&p+n<=view.byteLength,now:()=>clock,
    accept:pc=>pc===42,dispatch(...args){calls.push(args);hook?.()}})
assert.equal(timers.timeGetDevCaps(60,8),129)
assert.equal(timers.timeGetDevCaps(4,4),129)
assert.equal(view.getUint32(4,true),0)
assert.equal(timers.timeGetDevCaps(4,8),0)
assert.deepEqual([view.getUint32(4,true),view.getUint32(8,true)],[1,65535])
assert.equal(timers.timeBeginPeriod(0),97)
assert.equal(timers.timeBeginPeriod(5),0)
assert.equal(timers.timeBeginPeriod(5),0)
assert.equal(timers.timeEndPeriod(5),0)
assert.equal(timers.periodRequests(5),1)
assert.equal(timers.timeEndPeriod(5),0)
assert.equal(timers.timeEndPeriod(5),97)
for(const args of [[0,5,42,0,1],[33,5,43,0,1],[33,5,42,0,16],[33,-1,42,0,0]])
    assert.equal(timers.timeSetEvent(...args),0)
assert.equal(timers.deadline(),Infinity)
const periodic=timers.timeSetEvent(33,5,42,11,1)
const once=timers.timeSetEvent(24,0,42,22,0)
clock+=23
assert.equal(timers.pump(),0)
clock+=10
assert.equal(timers.pump(),2)
assert.deepEqual(calls,[[42,once,0,22,0,0],[42,periodic,0,11,0,0]])
assert.equal(timers.timeKillEvent(once),97)
clock+=33007
assert.equal(timers.pump(),1)
assert.equal(timers.deadline(),clock+26)
const late=timers.timeSetEvent(27,0,42,0,0)
hook=()=>{
    assert.throws(()=>timers.pump(),/recursive/)
    assert.equal(timers.timeKillEvent(late),0)
    assert.equal(timers.timeKillEvent(periodic),0)
}
clock+=50
assert.equal(timers.pump(),1)
assert.equal(timers.deadline(),Infinity)
