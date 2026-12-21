import assert from 'node:assert/strict'
import {coreCom} from '../web/com.mjs'
import {coreAvi} from '../web/avi.mjs'

// A two-frame volume exercises the same boundary as the guest overlay
// without allocating a large file. No host filesystem or codec is involved.
for(const Memory of [ArrayBuffer,SharedArrayBuffer]){
    const guest=new Uint8Array(new Memory(1056),16,1024)
    const view=new DataView(guest.buffer,guest.byteOffset,guest.length)
    const get=p=>view.getUint32(p,true),put=(p,x)=>view.setUint32(p,x,true)
    const {objects,register,retain,drop}=coreCom({guest,put,span:(p,n)=>p>0&&p+n<=guest.length}),file={f:{data:new Uint8Array(),size:0}}
    let serial=500,closed=0,fail=false
    const video={objects,retain,drop,object(type,names,widths,run){
        assert.equal(names.length,widths.length)
        const id=serial+=4
        register(id,type,run)
        Object.assign(objects.get(id),{names,widths})
        return id
    }}
    const released=[]
    const avi=coreAvi({guest,view,get,put,video,release:p=>released.push(p),limit:288,str:()=>'x.avi',open:()=>file,
        commit(h,data){
            assert.equal(h,file)
            if(fail)return false
            h.f={size:data.length,data}
            return true
        },close:h=>{assert.equal(h,file);closed++}})
    avi.init()
    assert.equal(avi.createFile(4,8,0x1002,0),0)
    const id=get(4),info=64,fmt=300,pixels=400
    put(info,0x73646976);put(info+20,1001);put(info+24,30000)
    put(info+60,1);put(info+64,1)
    const call=(ptr,slot,name,...args)=>{
        const obj=objects.get(ptr)
        assert.equal(obj.names[slot],name)
        assert.equal(obj.widths[slot],1+args.length)
        return obj.run(slot,...args)
    }
    assert.equal(call(id,5,'CreateStream',8,info),0)
    const stream=get(8)
    assert.equal(video.drop(id),1)
    put(fmt,40);put(fmt+4,1);put(fmt+8,1);put(fmt+12,0x200001)
    const format=()=>call(stream,7,'SetFormat',0,fmt,40)
    put(fmt+20,3)
    assert.equal(format(),0x8004406b)
    put(fmt+20,4)
    assert.equal(format(),0)
    assert.equal(file.f.size,232)
    const write=(start,flags=0)=>call(stream,9,'Write',start,1,pixels,4,flags,12,16)
    put(pixels,0xabcdef01)
    assert.equal(write(0,8),0x80044069)
    assert.equal(write(0),0)
    assert.deepEqual([get(12),get(16)],[1,4])
    put(pixels,0x11223344)
    put(12,77);put(16,88)
    function unchanged(pos){
        const before=file.f.data.slice()
        assert.equal(write(pos),0x8004406e)
        assert.deepEqual(file.f.data,before)
        assert.deepEqual([get(12),get(16)],[77,88])
    }
    fail=true
    unchanged(1)
    fail=false
    assert.equal(write(1),0)
    put(12,77);put(16,88)
    unchanged(2)
    const result=new DataView(file.f.data.buffer)
    assert.equal(result.byteLength,288)
    assert.deepEqual([32,48,128,132,140,232,244].map(i=>result.getUint32(i,true)),
        [33367,2,1001,30000,2,0xabcdef01,0x11223344])
    assert.equal(video.drop(stream),0)
    assert.deepEqual(released,[id,stream])
    assert.equal(closed,1)
    assert.equal(objects.size,0)
    avi.exit()
}
