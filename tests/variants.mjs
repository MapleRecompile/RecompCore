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
await new Promise(done=>setTimeout(done,20))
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
