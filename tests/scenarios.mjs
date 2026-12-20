import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {replay} from '../web/scenarios.mjs'
const bytes=Uint8Array.of(0,1),sha=createHash('sha256').update(bytes).digest('hex')
const events=[]
const launch=mode=>({loadedBytes:bytes, ready(){events.push(mode)},input:x=>events.push(x),
    waitFor:x=>events.push(x),observe:()=>({frame:'ok',audio:1,bytes:4}),close(){events.push('close')}})
const scenario={steps:[{input:'keydown',until:'ready',check:x=>x.frame==='ok'&&x.audio>0}]}
assert.equal((await replay(scenario,launch,sha)).length,2)
assert.deepEqual(events,['cold','keydown','ready','close','warm','keydown','ready','close'])
await assert.rejects(replay(scenario,launch,'0'.repeat(64)),/unexpected/)
await assert.rejects(replay({...scenario,timeoutMs:20},()=>({...launch(),ready:()=>new Promise(()=>{})}),sha),/timeout/)
await assert.rejects(replay(scenario,(m,s,fail)=>({...launch(),observe(){fail('worker')}}),sha),/worker/)
let finishLaunch,closed=false
await assert.rejects(replay({...scenario,timeoutMs:20},()=>new Promise(done=>finishLaunch=done),sha),/timeout/)
finishLaunch({close(){closed=true}})
await new Promise(done=>setImmediate(done))
assert(closed)
