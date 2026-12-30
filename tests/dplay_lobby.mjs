import assert from 'node:assert/strict'
import {coreDirectPlayLobby} from '../web/dplay_lobby.mjs'

const guest=new Uint8Array(1024).fill(0x55)
const view=new DataView(guest.buffer)
const get=p=>view.getUint32(p,true)
let released=[],next=128
const support={guest,span:(p,n)=>p>=4&&p+n<=guest.length,alloc:n=>{const p=next;next+=n;return p},
    release:p=>released.push(p),method:i=>[0,1,2,8].includes(i)?0x1000+4*i:0}
const a=coreDirectPlayLobby(support)
const b=coreDirectPlayLobby({...support,alloc:()=>0})
assert.equal(a.DirectPlayLobbyCreateA(0,1021,0,0,0),0x80070057)
assert.equal(a.DirectPlayLobbyCreateA(0,4,1,0,0),0x80040110)
assert.equal(a.DirectPlayLobbyCreateA(0,4,0,0,1),0x80070057)
assert.equal(b.DirectPlayLobbyCreateA(0,4,0,0,0),0x8007000e)
assert.equal(get(4),0)
assert.equal(a.DirectPlayLobbyCreateA(0,4,0,0,0),0)
const obj=get(4)
assert.equal(get(obj),obj+4)
assert.equal(get(get(obj)+8*4),0x1020)
assert.equal(get(get(obj)+7*4),0)
assert.throws(()=>b.LobbyRelease(obj),/invalid COM receiver/)
assert.equal(a.LobbyQueryInterface(obj,16,8),0x80004002)
assert.equal(get(8),0)
for(const iid of ['9124b72d2c65d111a7a80000f803abfc','80afb41b03a3d0119c4f00a0c905425e',
                  '706ac62667b3cf11a02400aa006157ac','0000000000000000c000000000000046']){
    guest.set(Buffer.from(iid,'hex'),16)
    assert.equal(a.LobbyQueryInterface(obj,16,8),0)
    assert.equal(get(8),obj)
    assert.equal(a.LobbyRelease(obj),1)
}
assert.equal(a.LobbyAddRef(obj),2)
assert.equal(a.LobbyRelease(obj),1)
assert.deepEqual(released,[])
assert.equal(a.LobbyGetConnectionSettings(obj,1,0,32),0x80070057)
assert.equal(a.LobbyGetConnectionSettings(obj,0,0,1021),0x80070057)
for(const settings of [0,36]){
    assert.equal(a.LobbyGetConnectionSettings(obj,0,settings,32),0x8877042e)
    assert.equal(get(32),0x55555555)
    assert.equal(get(36),0x55555555)
}
assert.equal(a.LobbyRelease(obj),0)
assert.deepEqual(released,[obj])
assert.throws(()=>a.LobbyGetConnectionSettings(obj,0,0,32),/invalid COM receiver/)
assert.throws(()=>a.LobbyRelease(obj),/invalid COM receiver/)
