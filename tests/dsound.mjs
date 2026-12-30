import assert from 'node:assert/strict'
import {coreDirectSound} from '../web/dsound.mjs'

const guest=new Uint8Array(4096),view=new DataView(guest.buffer)
const put=(p,n)=>view.setUint32(p,n,true),get=p=>view.getUint32(p,true)
const span=(p,n)=>Number.isInteger(p)&&p>=4&&n<=guest.length-p
let next=512
const free=[]
const s=coreDirectSound({guest,span,alloc:n=>{const p=next;next+=n;return p},
    release:p=>free.push(p),method:(type,i)=>(type==='IDirectSound'?1000:2000)+i,windowExists:h=>h===123})
assert.equal(s.DirectSoundCreate(0,4093,0),0x80070057)
assert.equal(s.DirectSoundCreate(0,8,1),0x80040110)
assert.equal(s.DirectSoundCreate(0,8,0),0)
const device=get(8),d=s.objects.get(device)
assert.equal(get(get(device)+24),1006)
assert.equal(s.SetCooperativeLevel(device,5,2),0x80070057)
assert.equal(d.level,0)
guest.fill(0xab,20,120)
put(20,95)
assert.equal(s.GetCaps(device,20),0x80070057)
assert.equal(get(24),0xabababab)
put(20,96)
assert.equal(s.GetCaps(device,20),0)
assert.deepEqual([get(24),get(36),get(112),get(116)],[15,1,0,0xabababab])
const desc=128
put(desc,20)
put(desc+4,17)
put(desc+8,4)
assert.equal(s.CreateSoundBuffer(device,desc,12,0),0x80070057)
assert.equal(get(12),0)
put(desc+8,0)
assert.equal(s.CreateSoundBuffer(device,desc,12,0),0)
const primary=get(12)
assert.equal(get(get(primary)+56),2014)
assert.equal(s.CreateSoundBuffer(device,desc,12,0),0)
assert.equal(primary,get(12))
assert.equal(s.Release(primary),1)
const format=169
put(format,0x20001)
put(format+4,22050)
put(format+8,88200)
put(format+12,0x100004)
assert.equal(s.SetFormat(primary,format),0x88780046)
assert.equal(s.SetCooperativeLevel(device,123,2),0)
assert.equal(s.SetFormat(device,format),0x80070057)
assert.equal(s.SetFormat(primary,format),0)
const saved=s.objects.get(primary).format
put(format+8,44100)
assert.equal(s.SetFormat(primary,format),0x88780064)
assert.equal(saved,s.objects.get(primary).format)
assert.deepEqual(saved,{channels:2,rate:22050,bytesPerSecond:88200,align:4,bits:16})
// A second interface with exclusive privileges can configure its primary
// while the application retains the first interface and primary.
assert.equal(s.DirectSoundCreate(0,200,0),0)
const second=get(200)
assert.notEqual(second,device)
assert.equal(s.SetCooperativeLevel(second,123,3),0)
assert.equal(s.SetCooperativeLevel(second,123,4),0x80004001)
assert.equal(s.objects.get(second).level,3)
put(desc+4,1)
assert.equal(s.CreateSoundBuffer(second,desc,204,0),0)
const other=get(204)
assert.notEqual(other,primary)
put(format+8,88200)
assert.equal(s.SetFormat(other,format),0)
assert.deepEqual(s.objects.get(other).format,saved)
assert.equal(s.objects.get(other).owner,second)
assert.equal(s.objects.get(device).level,2)
assert.equal(s.Release(other),0)
assert.equal(s.objects.get(second).primary,0)
assert.equal(s.Release(second),0)
assert.equal(s.objects.get(primary).format,saved)
assert.equal(s.Release(device),1)
assert.equal(s.Release(primary),0)
assert.deepEqual(free,[other,second,primary,device])
assert.equal(s.objects.size,0)
assert.equal(s.GetCaps(device,20),0x80070057)

// Static 3D probe on an adapter with a distinct property-set vtable.
function probe(enabled){
    let fail=false
    const disposed=[]
    const api=coreDirectSound({guest,span,alloc(n){
        if(fail)return 0
        const ptr=next
        next+=n
        return ptr
    },release:p=>disposed.push(p),method:(type,i)=>type==='IKsPropertySet'?3000+i:4000+i,
    windowExists:()=>true,exposePropertySet:enabled})
    assert.equal(api.DirectSoundCreate(0,8,0),0)
    const d=get(8)
    const desc=40,format=71,out=12,iid=100,unknown=120,flags=140
    const property=Buffer.from('30acef315c51d011a9aa00aa0061be93','hex')
    guest.set(property,iid)
    guest.set(Buffer.from('0000000000000000c000000000000046','hex'),unknown)
    for(const [i,n] of [20,0x12,32,0,format].entries())put(desc+4*i,n)
    for(const [i,n] of [0x10001,22050,44100,0x100002,0].entries())put(format+4*i,n)
    const create=()=>api.CreateSoundBuffer(d,desc,out,0)
    if(!enabled){
        assert.equal(create(),0x80004001)
        assert.equal(get(out),0)
        assert.equal(api.Release(d),0)
        return
    }
    const invalid=0x80070057,badFormat=0x88780064,oom=0x8007000e
    for(const [addr,n,err] of [[desc+8,3,invalid],[desc+8,5,invalid],[desc+8,0xffffffff,invalid],
          [desc+12,1,invalid],[desc+16,4090,invalid],[format+4,0,badFormat],[format+8,44101,badFormat]]){
        const saved=get(addr)
        put(addr,n)
        assert.equal(create(),err)
        assert.equal(get(out),0)
        put(addr,saved)
    }
    fail=true
    assert.equal(create(),oom)
    fail=false
    assert.equal(api.objects.get(d).refs,1)
    assert.equal(create(),0)
    const b=get(out)
    const buf=api.objects.get(b)
    put(format+4,0)
    assert.equal(buf.size,32)
    assert.equal(buf.format.rate,22050)
    assert.equal(api.objects.get(d).primary,0)
    assert.equal(api.SetFormat(b,format),invalid)
    assert.equal(api.QueryInterface(d,iid,out),0x80004002)
    assert.equal(api.QueryInterface(b,4090,out),0x80004003)
    assert.equal(api.QueryInterface(b,iid,4095),0x80004003)
    fail=true
    assert.equal(api.QueryInterface(b,iid,out),oom)
    assert.equal(get(out),0)
    assert.equal(buf.refs,1)
    fail=false
    assert.equal(api.QueryInterface(b,iid,out),0)
    const p=get(out)
    assert.equal(get(get(p)+20),3005)
    assert.equal(api.QueryInterface(p,unknown,out),0)
    assert.equal(get(out),b)
    assert.equal(api.Release(b),2)
    assert.equal(api.QueryInterface(b,iid,iid),0)
    assert.equal(get(iid),p)
    guest.set(property,iid)
    assert.equal(api.Release(p),1)
    assert.equal(api.QueryInterface(p,iid,out),0)
    assert.equal(get(out),p)
    assert.equal(api.Release(p),1)
    assert.equal(api.Release(d),1)
    assert.equal(api.Release(b),1)
    put(flags,0x12345678)
    assert.equal(api.QuerySupport(b,iid,0,flags),invalid)
    assert.equal(api.QuerySupport(p,4090,0,flags),0x80004003)
    assert.equal(api.QuerySupport(p,iid,0,4094),0x80004003)
    assert.equal(api.QuerySupport(p,iid,0,flags),0x80004001)
    assert.equal(get(flags),0x12345678)
    assert.equal(api.Release(p),0)
    assert.deepEqual(disposed,[p,b,d])
    assert.equal(api.objects.size,0)
}
probe(false)
probe(true)
