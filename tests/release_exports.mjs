// Same linked binary, independent VMs. Test the getter before construction and
// after module startup without calling a method on an uninitialized object.
import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
const [project,suite,steps]=process.argv.slice(2),step=Number(steps)
const load=file=>import(pathToFileURL(resolve(project,file)))
const {dispatcher}=await load('tests/guest_dispatch.mjs')
const {guestExports}=await load('tests/guest_exports.mjs')
const {moduleTable}=await load('web/boot.mjs')
if(suite==='sound'){
    const {w,r,execute,build,threads,put,get,teb,symbols}=await dispatcher()
    const dll='bf2audio.dll',pc=symbols.get(dll+'!getSoundEngine')
    const modules=moduleTable(w),owner=Object.keys(modules).find(s=>s.toLowerCase()===dll)
    const sp=0xefffe00,ret=0xfdfff00
    function read(){
        w.enter(pc,sp);put(sp,ret);put(teb+52,77)
        const tid=threads.id
        for(let i=0;i<100000;++i){
            const s=w.run(step,tid)
            if(!s)continue
            if(s===1)assert.fail('unexpected getter host call')
            assert.equal(s,10)
            assert.equal(r[4],sp+4)
            assert.equal(r[8],ret)
            assert.equal(threads.id,tid)
            assert.equal(get(teb+52),77)
            return r[0]
        }
        assert.fail('engine getter did not return')
    }
    const before=read()
    assert(await execute(owner))
    const engine=read()
    assert(engine && get(engine)>=modules[owner].base && get(engine)<modules[owner].base+modules[owner].size)
    assert.equal(before,engine)
    assert.equal(w.count(),2)
    assert.equal(read(),engine)
    assert.equal(w.count(),2)
    console.log(JSON.stringify({wasm:build,before:!!before,stable:before===engine,calls:3}))
}else if(suite==='math'){
    const {w,r,host,build,threads,put,get,view,teb,symbols}=await dispatcher()
    const pc=symbols.get('msvcr71.dll!atan2'),sp=0xefffe00,ret=0xfdfff00
    const inputs=[[0,0,0],[-0,0,-0],[0,-0,Math.PI],[-0,-0,-Math.PI],
        [Infinity,Infinity,Math.PI/4],[NaN,1,NaN],[1,NaN,NaN]]
    for(const [x,y,expected] of inputs){
        w.enter(pc,sp);put(sp,ret);put(teb+0x400,41)
        view.setFloat64(sp+4,x,true);view.setFloat64(sp+12,y,true)
        const tid=threads.id
        host()
        assert.equal(r[4],sp+4);assert.equal(r[8],ret);assert.equal(threads.id,tid)
        assert.equal(w.pop_float(),expected)
        assert.equal(get(teb+0x400),41)
    }
    console.log(JSON.stringify({wasm:build,calls:inputs.length}))
}else if(suite==='numeric'){
    const {invoke,report,p,q,m,out,tmp,get,put,view}=await guestExports('d3dx9_25.dll',step)
    const f=x=>new Uint32Array(Float32Array.of(x).buffer)[0]
    const set=(a,xs)=>xs.forEach((x,i)=>put(a+4*i,f(x)))
    const call=(name,...args)=>invoke('D3DX'+name,'stdcall',0,...args)
    function check(name,n,...args){
        put(out-4,0x12345678);put(out+n*4,0x89abcdef)
        assert.equal(call(name,out,...args),out,name)
        assert.equal(get(out-4),0x12345678);assert.equal(get(out+n*4),0x89abcdef)
        return Array.from({length:n},(_,i)=>view.getFloat32(out+4*i,true))
    }
    const zero=Array(16).fill(0)
    set(m,zero);set(p,zero);set(q,zero);set(tmp,zero)
    for(const name of ['MatrixScaling','MatrixTranslation','MatrixRotationYawPitchRoll','MatrixRotationZ']){
        const v=check(name,16,...(name==='MatrixRotationZ'?[f(NaN)]:[f(NaN),0,0]))
        assert(v.some(Number.isNaN),name)
    }
    for(const [name,args] of [['MatrixOrthoLH',[0,0,0,0]],['MatrixOrthoOffCenterLH',[0,0,0,0,0,0]],
        ['MatrixPerspectiveFovLH',[0,0,0,0]]]){
        assert(check(name,16,...args).some(x=>!Number.isFinite(x)),name)
    }
    assert.deepEqual(check('MatrixMultiply',16,p,q),zero)
    assert.deepEqual(check('MatrixTranspose',16,p),zero)
    assert.equal(check('MatrixLookAtLH',16,p,q,tmp)[15],1)
    for(const name of ['Vec3Normalize','PlaneNormalize','PlaneTransform','Vec3TransformNormal']){
        const n=name.startsWith('Plane')?4:3
        const v=check(name,n,p,...(name.includes('Transform')?[m]:[]))
        assert(v.every(x=>x===0),name)
    }
    assert(check('Vec3TransformCoord',3,p,m).every(Number.isNaN))
    put(out,0xfeedbeef)
    assert.equal(call('Vec3TransformCoordArray',out,16,p,16,m,0),out)
    assert.equal(call('Float32To16Array',out,p,0),out)
    assert.equal(get(out),0xfeedbeef)
    put(p,0x0000ffff)
    assert.equal(call('GetShaderVersion',p),0x0000ffff)
    console.log(JSON.stringify(report()))
}else if(suite==='memory'){
    const {invoke,report,p,guest}=await guestExports('memory.dll',step)
    guest[p]=0
    const status=arg=>invoke('?getStatus@memory@hfe@dice@@YAPADPBD@Z','cdecl',0,arg)
    const a=status(p)
    assert(a && status(0)===a)
    assert.equal(Buffer.from(guest.subarray(a,guest.indexOf(0,a))).toString(),'Memory.dll Ver:1.01 Date:2005/01/10 - Final')
    invoke('?bf_free@memory@hfe@dice@@YAXPAX@Z','cdecl',0,0)
    assert.equal(status(p),a)
    console.log(JSON.stringify(report()))
}else if(suite==='pattern'){
    const {invoke,report,p,q,m,out,tmp,get,put,guest}=await guestExports('pcregexp.dll',step)
    const string='?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@'
    const call=(name,...args)=>invoke(name.replace('|',string),'thiscall',p,...args)
    // VC7 std::string with inline storage.
    function assign(ptr,text){
        assert(text.length<16)
        guest.fill(0,ptr,ptr+28)
        guest.set(Buffer.from(text),ptr+4)
        put(ptr+20,text.length)
        put(ptr+24,15)
        return ptr
    }
    for(const raw of [true,false]){
        guest.fill(0,p,q)
        assign(q,'(')
        assign(m,'')
        const ctor=raw?'??0PME@@QAE@PBDABV|@Z':'??0PME@@QAE@ABV|0@Z'
        assert.equal(call(ctor,raw?q+4:q,m),p)
        const match=(text,start)=>call('?match@PME@@QAEHABV|I@Z',assign(out,text),start)|0

        assert.equal(match('abc',0),0)
        const pair=call('?getMarkers@PME@@QAEPAU?$pair@HH@std@@I@Z',0)
        assert.equal(pair,0)
        assert.equal(call('??APME@@QAE?AV|H@Z',tmp,0),tmp)
        assert.equal(get(tmp+20),0);assert.equal(get(tmp+24),15);assert.equal(guest[tmp+4],0)
        call('?reset@PME@@QAEXXZ')
        call('??1PME@@QAE@XZ')
    }
    console.log(JSON.stringify(report()))
}else throw Error('unknown fixture')
