// Suspend a real guest lock call at EnterCriticalSection, then resume its caller.
import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
const {dispatcher}=await import(pathToFileURL(resolve(process.argv[2],'tests/guest_dispatch.mjs')))
const step=Number(process.argv[3])
assert([1,4096].includes(step))
const {w,r,get,put,host,symbols,execute,build,threads,finishThread}=await dispatcher()
assert(await execute('msvcp71.dll'))
const lock='?_Lock@_Mutex@std@@QAEXXZ',unlock='?_Unlock@_Mutex@std@@QAEXXZ'
const enter='??0_Lockit@std@@QAE@H@Z',leave='??1_Lockit@std@@QAE@XZ'
const p=0x30000,q=p+64,ret=0xfdfff00,entries={}
function resume(thread,sp,words,block){
    for(let i=0;i<50000;i++){
        const status=w.run(step,threads.id)
        if(!status)continue
        if(status===1){
            const pc=r[8],address=get(r[4]+4)
            host()
            if(threads.blocked){
                assert(block)
                assert.equal(pc,symbols.get('kernel32.dll!EnterCriticalSection'))
                return address
            }
            continue
        }
        assert.equal(status,10)
        assert(!block)
        assert.equal(threads.id,thread)
        assert.equal(r[8],ret)
        assert.equal(r[4],sp+4+4*words)
        assert.equal(get(r[4]),0xfeedbeef)
        return r[0]
    }
    assert.fail('unfinished VC7 lock call')
}
function call(name,self,args=[],block=false){
    const pc=symbols.get('msvcp71.dll!'+name),sp=threads.id===1?0xefffe00:0xedffe00
    assert(pc,name)
    if([lock,unlock,enter,leave].includes(name)){
        const entry=entries[name]??={words:args.length,calls:0}
        entry.calls++
    }
    w.enter(pc,sp)
    r[1]=self
    put(sp,ret)
    args.forEach((v,i)=>put(sp+4+i*4,v))
    put(sp+4+4*args.length,0xfeedbeef)
    return resume(threads.id,sp,args.length,block)
}
for(const id of [-1,0,1]){
    const mutex=id<0
    const acquire=mutex?lock:enter,release=mutex?unlock:leave,args=mutex?[]:[id]
    if(mutex)assert.equal(call('??0_Mutex@std@@QAE@XZ',p),p)
    call(acquire,p,args)
    const peer=threads.create(0x401080,0,0,false)
    assert(threads.schedule()&&threads.id===peer.id)
    const address=call(acquire,mutex?p:q,args,true)
    assert(address)
    if(mutex)assert.equal(address,get(p))
    const state=()=>[get(address+8),get(address+12)]
    assert.deepEqual(state(),[1,1])
    assert(threads.blocked&&threads.schedule()&&threads.id===1)
    call(release,p)
    assert(threads.schedule()&&threads.id===peer.id)
    assert.deepEqual(state(),[1,peer.id])
    resume(peer.id,0xedffe00,args.length,false)
    if(!mutex)assert.equal(get(q),id)
    call(release,mutex?p:q)
    assert.deepEqual(state(),[0,0])
    finishThread(0)
    assert(threads.schedule()&&threads.id===1)
    if(mutex)call('??1_Mutex@std@@QAE@XZ',p)
}
console.log(JSON.stringify({wasm:build,entries}))
