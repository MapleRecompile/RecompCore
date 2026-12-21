// Reject only the first CRT allocation after entry. The linked library handles
// the refusal, including any retries and exception construction.
import assert from 'node:assert/strict'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const project=process.argv[2],step=Number(process.argv[3])
const load=name=>import(pathToFileURL(resolve(project,name)))
const {dispatcher}=await load('tests/guest_dispatch.mjs')
const {moduleTable}=await load('web/boot.mjs')
// Use the real JS import path so the fixture sees each malloc before service.
globalThis.BF2_TRACE=true
assert([1,4096].includes(step))
const now=()=>4294968.25
const p=0x30000,q=p+512,raw=q+512,sp=0xefffe00,ret=0xfdfff00,filter=0x401080
const dll='msvcp71.dll',cases=[],entries={}
let wasm
for(const type of ['D','G']){
    const alloc=type+'U?$char_traits@'+type+'@std@@V?$allocator@'+type+'@2@@'
    const str='?$basic_string@'+alloc+'std@@'
    for(const [sig,arg] of [
        ['??0|QAE@ABV01@@Z',q],['??0|QAE@PB~@Z',raw],
        ['??4|QAEAAV01@ABV01@@Z',q],['??4|QAEAAV01@PB~@Z',raw],
        ['??Y|QAEAAV01@ABV01@@Z',q],['??Y|QAEAAV01@PB~@Z',raw],
        ['??Y|QAEAAV01@~@Z',65],['?push_back@|QAEX~@Z',65],['?append@|QAEAAV12@PB~@Z',raw],
        ...(type==='D'?[['?append@|QAEAAV12@ABV12@@Z',q],['?assign@|QAEAAV12@PBD@Z',raw]]:[])
    ])cases.push([dll,sig.replace('|',str).replace('~',type),p,[arg],type])
    for(const kind of type==='D'?['i','']:[''])
        cases.push([dll,'??0?$basic_'+kind+'stringstream@'+alloc+'std@@QAE@ABV?$basic_string@'+alloc+'1@H@Z',p,[q,kind?1:3,1],type])
    if(type==='D')for(const kind of ['o',''])
        cases.push([dll,'??0?$basic_'+kind+'stringstream@'+alloc+'std@@QAE@H@Z',p,[kind?2:3,1],type])
}
cases.push([dll,'?_Register@facet@locale@std@@QAEXXZ',p,[]],
    [dll,'??0?$basic_streambuf@DU?$char_traits@D@std@@@std@@IAE@XZ',p,[]],
    ['memory.dll','?bf_malloc@memory@hfe@dice@@YAPAXIH@Z',0,[128,0]],
    ['textureatlasbuilder.dll','?create@ITextureAtlas@textureatlas@@SIPAV12@PAUIDirect3DDevice9@@@Z',0,[]],
    ['textureatlasbuilder.dll','?create@ITextureAtlasConfiguration@textureatlas@@SIPAV12@XZ',0,[]])
for(const [lib,api,self,args,type] of cases){
    const {w,r,get,put,guest,symbols,host,teb,threads,execute,build,records}=await dispatcher({now})
    wasm??=build
    assert.equal(wasm,build)
    const modules=moduleTable(w)
    const owner=Object.keys(modules).find(n=>n.toLowerCase()===lib)
    assert(await execute(owner))
    const pc=symbols.get(lib+'!'+api)
    assert(pc,api)
    const malloc=symbols.get('msvcr71.dll!malloc')
    assert(malloc)
    w.enter(symbols.get('kernel32.dll!SetUnhandledExceptionFilter'),sp)
    put(sp,ret);put(sp+4,filter)
    assert.equal(w.run(step,threads.id),1);host()
    assert.equal(r[8],ret)
    if(type){
        const wide=type==='G',capacity=wide?7:15
        const encode=s=>Buffer.from(s+'\0',wide?'utf16le':'latin1')
        guest.set(encode('x'.repeat(48)),raw)
        put(q+4,raw);put(q+20,48);put(q+24,48)
        if(!api.startsWith('??0')){
            guest.set(encode('a'.repeat(capacity)),p+4)
            put(p+20,capacity);put(p+24,capacity)
        }
    }
    w.enter(pc,sp);put(sp,ret);r[1]=self
    args.forEach((x,i)=>put(sp+4+4*i,x))
    const data=guest.slice(raw,raw+100)
    const caller=threads.id
    let rejected=0,attempts=0,handler=0,retry=0
    for(let i=0;i<200000&&r[8]!==filter&&r[8]!==ret;i++){
        const status=w.run(step,threads.id)
        if(!status)continue
        if(status===10)break
        assert.equal(status,1,api)
        if(r[8]===malloc&&++attempts===1){
            // Exhaust the arena without allocating host memory. Restore the
            // caller's argument before resuming its new-handler path.
            const slot=r[4]+4
            rejected=get(slot)
            put(slot,0xffffffff)
            put(teb+0x400,0)
            host()
            assert.deepEqual([r[0],get(teb+0x400),r[4]],[0,12,slot])
            put(slot,rejected)
            continue
        }
        if(r[8]===malloc)retry=get(r[4]+4)
        if(r[8]===symbols.get('msvcr71.dll!_callnewh'))handler++
        host()
    }
    assert.equal(threads.id,caller)
    assert(rejected>0,api)
    const string=api.includes('basic_string@')&&!api.includes('stream')
    const throws=lib===dll&&!string
    assert.equal(handler,lib===dll?1:0)
    assert.equal(attempts,string?2:1)
    assert.equal(r[8]===filter,throws,api)
    let outcome
    if(r[8]===filter){
        const rec=get(get(r[4]+4)),types=get(get(rec+28)+12)
        const start=get(get(types+4)+4)+8
        outcome=Buffer.from(guest.subarray(start,guest.indexOf(0,start))).toString()
        assert.equal(outcome,'.?AVbad_alloc@std@@')
        assert.deepEqual([get(rec),get(rec+4),get(rec+16),get(rec+20)],[0xe06d7363,1,3,0x19930520])
        r[0]=1;r[8]=get(r[4]);r[4]+=8
        await execute('BF2.exe',true)
        assert.equal(records.at(-1).exitCode>>>0,0xe06d7363)
    }else{
        assert.equal(r[8],ret,api)
        assert.equal(r[4],sp+4+(lib===dll?args.length*4:0))
        if(string){
            const unit=type==='G'?2:1
            const prefix=api.startsWith('??Y')||api.startsWith('?append')||api.startsWith('?push_back')
            const expected=(prefix?'a'.repeat(unit===1?15:7):'')+(args[0]===65?'A':'x'.repeat(48))
            const bytes=Buffer.from(expected+'\0',unit===1?'latin1':'utf16le')
            assert.equal(retry,bytes.length)
            assert.equal(get(p+20),expected.length)
            assert.equal(get(p+24),expected.length)
            const dest=get(p+4)
            assert(dest&&dest!==raw)
            assert.deepEqual(Buffer.from(guest.slice(dest,dest+bytes.length)),bytes)
            assert.deepEqual(guest.slice(raw,raw+100),data)
            if(!api.startsWith('?push_back'))assert.equal(r[0],p)
            outcome='exact capacity retry'
        }else{
            assert.equal(r[0],0)
            outcome='null'
        }
    }
    entries[api]={lib,words:args.length,rejected,retry,attempts,handler,outcome}

}
console.log(JSON.stringify({wasm,entries}))
