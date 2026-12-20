import assert from 'node:assert/strict'
import {OrderedUploads} from '../web/uploads.mjs'
import {bands} from '../web/bands.mjs'
import {corePitch} from '../web/pitch.mjs'
assert.deepEqual([0,1,256,257].map(corePitch),[0,256,256,512])
assert.deepEqual(bands([1,0,0,1,1,1],[0,0,0,0,0,0],2),[[0,3]])
const retired=[],writes=[],copies=[]
const device={createBuffer:d=>d,queue:{writeBuffer:(b,start,data,offset,n)=>writes.push(data.slice(offset,offset+n))}}
const u=new OrderedUploads(device,b=>retired.push(b),{})
const op=u.texture({},Uint8Array.of(1,2,3,4),{bytesPerRow:2,rowsPerImage:2},{depthOrArrayLayers:1})
u.flush(); u.flush()
assert.equal(writes.length,1)
assert.equal(writes[0][256],3)
assert.equal(writes[0][255],0)
u.replay({copyTextureToBuffer(){throw Error()},copyBufferToTexture:s=>copies.push(s)},op)
assert.equal(copies[0].bytesPerRow,256)
u.reset(); u.reserve(64); u.release(); u.release()
assert.equal(retired.length,1)
