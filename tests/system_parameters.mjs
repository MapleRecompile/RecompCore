import assert from 'node:assert/strict'
import {coreSystemParameters} from '../web/system_parameters.mjs'
for(const Buffer of [ArrayBuffer,SharedArrayBuffer]){
    const view=new DataView(new Buffer(88),8,64)
    const p=13,get=offset=>view.getUint32(p+offset,true),put=(offset,v)=>view.setUint32(p+offset,v,true)
    let error=99
    const make=()=>coreSystemParameters(view,n=>error=n)
    const {invoke,state}=make()
    for(const key of [58,52,50]){
        const size=key===50?24:8
        put(0,size);put(size,0xcccccccc)
        assert.equal(invoke(key,size,p,0),1)
        assert.equal(get(4),2)
        put(4,6)
        if(size===24)put(20,987)
        assert.equal(invoke(key+1,size,p,0),1)
        put(4,0)
        assert.equal(invoke(key,size,p,0),1)
        assert.equal(get(4),6)
        if(size===24)assert.equal(get(20),987)
        assert.equal(get(size),0xcccccccc)
        assert.equal(error,99)
    }
    const prior=structuredClone(state)
    for(const [args,code] of [[[50,24,42,0],998],[[50,8,p,0],87],[[50,24,0,0],998],
        [[52,8,p,0],87],[[53,8,p,0],87],[[17,0,0,0],50],[[48,0,50,0],998],[[8193,0,1,8],87]]){
        assert.equal(invoke(...args),0)
        assert.equal(error,code)
        assert.deepEqual(state,prior)
    }
    assert.equal(invoke(48,0,p,0),1)
    assert.deepEqual([0,4,8,12].map(get),[0,0,1024,768])
    for(const action of [94,16]){
        put(0,99)
        assert.equal(invoke(action,0,p,0),1)
        assert.equal(get(0),0)
    }
    assert.equal(invoke(8193,0,3000,3),1)
    assert.equal(invoke(8192,0,p,0),1)
    assert.equal(get(0),3000)
    assert.equal(make().invoke(8192,0,p,0),1)
    assert.equal(get(0),0)
}
