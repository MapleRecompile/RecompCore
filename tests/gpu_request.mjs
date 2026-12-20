import assert from 'node:assert/strict'
import {getEventListeners} from 'node:events'
import {coreGpuRequest} from '../web/gpu_request.mjs'

const controller=new AbortController()
const {signal}=controller
const empty=()=>assert.equal(getEventListeners(signal,'abort').length,0)
const fail=()=>{throw Error('adapter failure')}
assert.equal(await coreGpuRequest(signal,()=>42),42)
empty()
await assert.rejects(coreGpuRequest(signal,fail),/adapter failure/)
empty()
await assert.rejects(coreGpuRequest(signal,async()=>fail()),/adapter failure/)
empty()

let resolve,reject
const late=[]
const first=coreGpuRequest(signal,()=>new Promise(done=>resolve=done),value=>late.push(value))
const second=coreGpuRequest(signal,()=>new Promise((_,fail)=>reject=fail))
controller.abort(Error('retired'))
await assert.rejects(first,/retired/)
await assert.rejects(second,/retired/)
await assert.rejects(coreGpuRequest(signal,fail),/retired/)
empty()
resolve(15)
reject(Error('late failure'))
await Promise.resolve()
assert.deepEqual(late,[15])
