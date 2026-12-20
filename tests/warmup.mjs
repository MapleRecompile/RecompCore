import assert from 'node:assert/strict'
import {CoreWarmup} from '../web/warmup.mjs'
let saved='corrupt'
const store={getItem:()=>saved,setItem:(k,s)=>saved=s}
const plan=(v=1)=>new CoreWarmup(store,'sample',v,[16,32])
const p=plan()
for(const x of [16,32,32,12])p.record(x)
p.save()
const seen=[]
await plan().run(x=>seen.push(x),{limit:1,budgetMs:500})
assert.deepEqual(seen,[32])
assert.equal(plan(2).counts.size,0)
await plan().run(x=>seen.push(x),{budgetMs:0})
assert.deepEqual(seen,[32])
assert.deepEqual(await plan().run(()=>{throw Error()},{concurrency:1,budgetMs:500}),[32,16])
for(const invalid of [[12,1],[16,1],[32,-1],[32,1,2],null]){
    saved=JSON.stringify({version:1,rows:[[16,1],invalid]})
    assert.equal(plan().counts.size,0)
}

// Gate the first two jobs without measuring elapsed time.
{
    const warm=new CoreWarmup(store,'ranked',2,[1,2,3,4])
    for(const id of [1,2,2,3,3,3,4,4,4,4])warm.record(id)
    const requested=[],release=[],controller=new AbortController()
    const done=warm.run(id=>{
        requested.push(id)
        return new Promise(resolve=>release.push(resolve))
    },{limit:3,budgetMs:Infinity,concurrency:2,signal:controller.signal})
    assert.deepEqual(requested,[4,3])
    release[0]()
    await Promise.resolve()
    assert.deepEqual(requested,[4,3,2])
    controller.abort()
    release[1]()
    release[2]()
    await done
    assert.deepEqual(requested,[4,3,2])
}
