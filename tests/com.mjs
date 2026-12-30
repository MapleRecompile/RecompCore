import assert from 'node:assert/strict'
import {coreCom,coreSta} from '../web/com.mjs'

let tid=1
const sta=coreSta(()=>tid)
assert.equal(sta.CoInitialize(1),0x80070057)
assert.throws(sta.CoUninitialize,/unbalanced/)
assert.equal(sta.CoInitialize(0),0)
assert.equal(sta.CoInitialize(0),1)
sta.CoUninitialize()
tid=2
assert.equal(sta.CoInitialize(0),0)
sta.CoUninitialize()
assert.throws(sta.CoUninitialize,/unbalanced/)
tid=1
assert.equal(sta.CoInitialize(0),1)
sta.CoUninitialize()
sta.CoUninitialize()
assert.equal(sta.CoInitialize(0),0)
sta.CoUninitialize()

const guest=new Uint8Array(65536),view=new DataView(guest.buffer)
const get=p=>view.getUint32(p,true),put=(p,v)=>view.setUint32(p,v,true)
const span=(p,n)=>p>0&&p+n<=guest.length
const {objects,register,retain,drop,query,replace}=coreCom({guest,put,span,interfaces:{A:['aa','B'],B:['bb','A']}})
register(4,'A')
assert.throws(()=>register(4,'A'),/allocation/)
assert.equal(query(4,8,24),0x80004002)
assert.equal(objects.get(4).refs,1)
objects.get(4).refs=0xffffffff
assert.throws(()=>retain(4),/overflow/)
objects.get(4).refs=1
const slots=new Map()
replace(slots,1,{ref:4})
drop(4)
objects.get(4).dispose=()=>{
    assert.throws(()=>drop(4),/receiver/)
    assert.throws(()=>retain(4),/receiver/)
    assert.equal(slots.get(1).ref,8)
    register(4,'B')
    replace(slots,1,{ref:4})
}
register(8,'A')
replace(slots,1,{ref:8})
assert.equal(objects.get(8).refs,1)
assert.equal(slots.get(1).ref,4)
assert.equal(objects.get(4).refs,2)
replace(slots,1,{ref:4})
assert.throws(()=>replace(slots,1,{ref:12}),/receiver/)
assert.equal(slots.get(1).ref,4)
assert.equal(drop(4),1)
replace(slots,1,{ref:0})
assert.equal(drop(8),0)
assert.equal(objects.size,0)
