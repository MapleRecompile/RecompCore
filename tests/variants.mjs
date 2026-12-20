import assert from 'node:assert/strict'
import {CoreVariants} from '../web/variants.mjs'
const cache={epoch:1}
let raw
const storage={write:value=>raw=value,read:()=>raw}
const a={pipelineLayoutKey:'A'},b={pipelineLayoutKey:'B'}
const initial=new CoreVariants(cache,'v1',storage)
initial.observe(a,'state1',{x:1},'list')
await initial.save()
assert(!raw.includes('"x"'))
const hits=[]
const second=new CoreVariants(cache,'v1',storage,(p,s)=>hits.push([p,s.x]))
await second.load()
second.observe(a,'state2',{x:2},'list')
second.observe(b,'state1',{x:1},'list')
clearTimeout(second.runTimer)
await second.run()
assert.deepEqual(hits,[[a,1]])
await second.save()
const retired=new CoreVariants(cache,'v2',storage)
await retired.load()
assert.equal(retired.hints.length,0)
raw='broken'
await retired.load()
assert.equal(retired.hints.length,0)
let finish
const delayed=new CoreVariants(cache,'v1',{read:()=>new Promise(resolve=>{finish=resolve}),write:()=>assert.fail()})
const reading=delayed.load()
delayed.observe(a,'x',{},'list')
delayed.dispose()
finish(JSON.stringify({version:'v1',rows:[['id','key',1]]}))
await reading
delayed.observe(b,'y',{},'list')
await delayed.save()
assert.deepEqual([delayed.programs.size,delayed.states.size,delayed.counts.size,delayed.hints.length],[0,0,0,0])
for(const invalid of [['x','key',1],['abc','key',1],['b','key',0],['b','key',2,3],null]){
    raw=JSON.stringify({version:'v1',rows:[['abc','key',1],invalid]})
    const bad=new CoreVariants(cache,'v1',storage)
    await bad.load()
    assert.equal(bad.hints.length,0)
}

for(const rows of [Array.from({length:129},(_,i)=>['abc','s'+i,1]),[['abc','x'.repeat(65536),1]]]){
    raw=JSON.stringify({version:'v1',rows})
    const hints=new CoreVariants(cache,'v1',storage)
    await hints.load()
    assert.deepEqual(hints.hints,[])
    hints.dispose()
}

// A late write from a retired GPU must not overwrite its replacement's
// ranking. Separate CacheStorage adapters can refer to the same URL.
for(const failed of [false,true]){
    const writes=[]
    let complete
    const storageFor=version=>({scope:'same-url',write:async raw=>{
        const data=JSON.parse(raw)
        assert.equal(data.version,version)
        if(version==='old')await new Promise((resolve,reject)=>complete=failed?reject:resolve)
        writes.push([version,data.rows[0][1]])
    }})
    const old=new CoreVariants(cache,'old',storageFor('old'))
    old.observe(a,'before',{},'list')
    const saving=old.save()
    await Promise.resolve()
    old.dispose()
    const next=new CoreVariants(cache,'new',storageFor('new'))
    next.observe(b,'after',{},'list')
    const another=next.save()
    next.observe(b,'latest',{},'list')
    next.observe(b,'latest',{},'list')
    const newest=next.save()
    assert.deepEqual(writes,[])
    complete(Error('storage failed'))
    await Promise.all([saving,another,newest])
    assert.deepEqual(writes,failed?[['new','latest']]:[['old','before'],['new','latest']])
    next.dispose()
}
assert.equal(CoreVariants.writes.size,0)

// A newer miss supersedes even a valid pending read from the same generation.
{
    let deliver
    const hints=new CoreVariants(cache,'v1',{read:()=>new Promise(done=>deliver=done)})
    const stale=hints.load(),finishOld=deliver
    const latest=hints.load()
    deliver('broken')
    await latest
    finishOld(JSON.stringify({version:'v1',rows:[['a','state',1]]}))
    await stale
    assert.equal(hints.hints.length,0)
    hints.dispose()
}

// Rank only previously observed live pairs. Hold a compile until the caller
// releases it, including a failure before the next ranked state is attempted.
{
    const attempts=[]
    let unpause
    const hints=new CoreVariants(cache,'v1',{read:()=>JSON.stringify({version:'v1',
        rows:Array.from({length:20},(_,i)=>['b','s'+i,i+1])})},async(program,state)=>{
        assert.equal(program,b)
        attempts.push(state)
        if(attempts.length===1)await new Promise((_,reject)=>unpause=reject)
    })
    await hints.load()
    clearTimeout(hints.runTimer)
    hints.programs.set('b',b)
    for(let i=0;i<20;i++)hints.states.set('s'+i,[i,'triangle-list'])
    const running=hints.run()
    assert.deepEqual(attempts,[19])
    unpause(Error('optional compile failed'))
    await running
    for(let i=0;i<16&&hints.left;i++){
        clearTimeout(hints.runTimer)
        await hints.run()
    }
    assert.deepEqual(attempts,Array.from({length:16},(_,i)=>19-i))
    hints.dispose()
}

// Each protocol dimension invalidates stored hints before live programs
// can be matched.
{
    const version=['core-pipelines-2','rev1','rgba8unorm',['feature-a']]
    const store={read:()=>JSON.stringify({version:JSON.stringify(version),rows:[['a','mask',1]]})}
    for(const [i,value] of ['other','rev2','bgra8unorm',['feature-b']].entries()){
        const next=[...version]
        next[i]=value
        const hints=new CoreVariants(cache,JSON.stringify(next),store)
        await hints.load()
        assert.deepEqual(hints.hints,[])
        hints.dispose()
    }
}
