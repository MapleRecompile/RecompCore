import assert from 'node:assert/strict'
import {corePCM} from '../web/pcm.mjs'
import {coreMouseButton} from '../web/mouse.mjs'
import {coreRead} from '../web/stream.mjs'
import {verify} from '../web/chunks.mjs'
const context={createBuffer:(n,len)=>{const data=Array.from({length:n},()=>new Float32Array(len)); return {getChannelData:c=>data[c]}}}
const audio=corePCM(context,{pcm:Uint8Array.of(0,128,64,192),channels:2,bits:8})
assert.deepEqual([...audio.getChannelData(0)],[-1,-0.5])
assert.deepEqual([...audio.getChannelData(1)],[0,0.5])
assert.deepEqual([0,1,2,3].map(i=>coreMouseButton(i)),[0,2,1,undefined])
const stream={queue:[Uint8Array.of(1),Uint8Array.of(2,3)],available:3}
const out=new Uint8Array(2)
assert.equal(coreRead(stream,out,true),2)
assert.equal(stream.available,3)
coreRead(stream,out)
assert.deepEqual([...out],[1,2])
assert.equal(stream.available,1)
assert.equal(await verify(new Blob(['a']),{bytes:1,chunks:[{offset:1,length:1}]}),false)
