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
assert.equal(c.size,2)
assert.deepEqual(c.stats,{hits:1,misses:3,coalesced:1,created:2,failed:0})
c.delete('["render","a"]')
assert.notEqual(await a,await c.request('render','a',make))
await assert.rejects(c.request('render','bad',()=>{throw Error('bad')}))
assert.ok(await c.request('render','bad',make))
const pending=c.request('render','z',make)
c.clear()
await assert.rejects(pending,/retired/)
assert.equal(c.size,0)
const shader=c.resource('shader','same',make)
assert.equal(c.resource('shader','same',make),shader)
assert.notEqual(c.resource('layout','same',make),shader)
c.clear()
assert.notEqual(c.resource('shader','same',make),shader)
let lose,resolve
const device={lost:new Promise(done=>lose=done)}
c.bind(device)
const waiting=c.request('render','lost',()=>new Promise(done=>resolve=done))
await Promise.resolve()
lose()
await Promise.resolve()
resolve(make())
await assert.rejects(waiting,/retired/)
assert.equal(c.size,0)
let oldLoss
c.bind({lost:new Promise(done=>oldLoss=done)}).bind({})
c.set('new',1)
oldLoss()
await Promise.resolve()
assert.equal(c.get('new'),1)

// A lost device can leave the original GPU compile unresolved. A replacement
// must be usable before the driver reports either success or failure.
for(const cause of ['clear','delete','set','lost']){
    const cache=new CorePipelines()
    let lost,finish
    cache.bind({lost:new Promise(resolve=>lost=resolve)})
    const first=cache.request('compute','deferred',()=>new Promise((resolve,reject)=>finish={resolve,reject}))
    const key='["compute","deferred"]'
    const retired=assert.rejects(first,/retired pipeline/)
    assert.equal(first,cache.request('compute','deferred',make))
    await Promise.resolve()
    const replacement=make()
    if(cause==='lost')lost()
    else if(cause==='clear')cache.clear()
    else if(cause==='delete')cache.delete(key)
    else cache.set(key,replacement)
    await retired
    assert.equal(cache.pending.size,0)
    if(cause==='lost')cache.bind({})
    assert.equal(await cache.request('compute','deferred',()=>replacement),replacement)
    if(cause==='delete')finish.reject(Error('late error'))
    else finish.resolve(make())
    await new Promise(resolve=>setImmediate(resolve))
    assert.equal(cache.get(key),replacement)
    assert.equal(cache.stats.failed,1)
}
assert.throws(()=>c.resource('shader','stale',()=>{c.bind({});return make()}),/retired resource/)
assert.equal(c.bucket('shader').size,0)

// Late callers between device loss and rebind cannot repopulate the cache.
for(const rejected of [true,false]){
    let lose,created=0
    const cache=new CorePipelines().bind({lost:new Promise((ok,fail)=>lose=rejected?fail:ok)})
    const build=()=>({serial:++created})
    const old=await cache.request('render','scene',build)
    lose(Error('lost'))
    await Promise.resolve()
    assert.equal(cache.device,null)
    assert.equal(cache.size,0)
    await assert.rejects(cache.request('render','scene',build),/retired/)
    assert.throws(()=>cache.set('scene',old),/retired/)
    assert.throws(()=>cache.resource('layout','scene',build),/retired/)
    await cache.compile('optional',build,()=>assert.fail('retired warmup'))
    assert.equal(created,1)
    cache.bind({})
    assert.notEqual(await cache.request('render','scene',build),old)
}

// Coalescing must preserve the cancellation contract of each caller.
for(const optionalFirst of [true,false])for(const outcome of ['loss','failure','success']){
    const cache=new CorePipelines().bind({})
    let finish,attempts=0
    const create=()=>new Promise((resolve,reject)=>{attempts++;finish={resolve,reject}})
    const required=()=>cache.request('render','shared',create)
    const optional=()=>cache.compile('["render","shared"]',create,()=>{})
    const first=optionalFirst?optional():required()
    const draw=required(),hint=optional()
    assert.equal(first,optionalFirst?hint:draw)
    await Promise.resolve()
    assert.equal(attempts,1)
    const pipeline=make()
    if(outcome==='loss'){
        cache.bind(null)
        await assert.rejects(draw,/retired/)
        assert.equal(await hint,undefined)
        finish.resolve(pipeline)
    }else if(outcome==='failure'){
        finish.reject(Error('compiler'))
        await Promise.all([assert.rejects(draw,/compiler/),assert.rejects(hint,/compiler/)])
    }else{
        finish.resolve(pipeline)
        assert.equal(await draw,pipeline)
        assert.equal(await hint,pipeline)
    }
    assert.equal(cache.pending.size,0)
    assert.equal(cache.size,+(outcome==='success'))
    assert.equal(cache.stats.failed,+(outcome!=='success'))
}

{
    let lose
    const device={lost:new Promise(done=>lose=done)}
    const cache=new CorePipelines().bind(device)
    assert.equal(await cache.waitForDevice(device,()=>42),42)
    await assert.rejects(cache.waitForDevice(device,()=>{throw Error('map failed')}),/map failed/)
    assert.equal(cache.deviceWaiters.size,0)
    const hang=()=>new Promise(()=>{})
    const fence=cache.waitForDevice(device,hang)
    const map=cache.waitForDevice(device,hang)
    await Promise.resolve()
    cache.clear()
    assert.equal(cache.deviceWaiters.size,2)
    lose()
    await Promise.all([fence,map].map(p=>assert.rejects(p,/closed or lost/)))
    assert.equal(cache.deviceWaiters.size,0)
    const next={}
    cache.bind(next)
    let started=false
    await assert.rejects(cache.waitForDevice(device,()=>started=true),/closed or lost/)
    const pending=cache.waitForDevice(next,()=>started=true)
    cache.bind(null).bind(next)
    await assert.rejects(pending,/closed or lost/)
    assert(!started)
    assert.equal(cache.deviceWaiters.size,0)
}
