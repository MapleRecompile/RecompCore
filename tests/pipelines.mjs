import assert from 'node:assert/strict'
import {CorePipelines} from '../web/pipelines.mjs'
const c=new CorePipelines()
let calls=0
const make=()=>({id:++calls})
const a=c.request('render','a',make)
assert.equal(a,c.request('render','a',make))
assert.equal(await a,await c.request('render','a',make))
assert.notEqual(await a,await c.request('compute','a',make))
assert.equal(calls,2)
c.delete('["render","a"]')
assert.notEqual(await a,await c.request('render','a',make))
await assert.rejects(c.request('render','bad',()=>{throw Error('bad')}))
assert.ok(await c.request('render','bad',make))
const pending=c.request('render','z',make)
c.clear()
await assert.rejects(pending,/retired/)
assert.equal(c.size,0)
