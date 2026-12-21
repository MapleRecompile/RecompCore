// Each exception gets a fresh dispatcher. Observe the guest filter before process exit.
import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
const {dispatcher}=await import(pathToFileURL(resolve(process.argv[2],'tests/guest_dispatch.mjs')))
const step=Number(process.argv[3])
assert([1,4096].includes(step))
const self=0x30000,other=self+64,out=self+128,raw=self+256,max=0xffffffff
const result={entries:{}},now=()=>4294968.25
for(const type of ['D','G']){
    const cls='?$basic_string@'+type+'U?$char_traits@'+type+'@std@@V?$allocator@'+type+'@2@@std@@'
    const range=[
        ['?substr@|QBE?AV12@II@Z',out,4,1],
        ['?erase@|QAEAAV12@II@Z',4,1],
        ['?replace@|QAEAAV12@IIABV12@@Z',4,1,other]
    ]
    if(type==='D')range.push(
        ['??0|QAE@ABV01@II@Z',other,4,1],
        ['?insert@|QAEAAV12@IPBD@Z',4,raw],
        ['?insert@|QAEAAV12@IABV12@@Z',4,other],
        ['?replace@|QAEAAV12@IIPBD@Z',4,1,raw],
        ['?compare@|QBEHIIABV12@II@Z',4,1,other,0,1],
        ['?compare@|QBEHIIPBDI@Z',4,1,raw,1])
    const length=[
        ['?resize@|QAEXI@Z',max],
        ['?append@|QAEAAV12@I~@Z',max,65],
        ['??0|QAE@I~@Z',max,65],
        ['??0|QAE@PB~I@Z',raw,max]
    ]
    if(type==='D')length.push(['?reserve@|QAEXI@Z',max],
        ['?assign@|QAEAAV12@PBDI@Z',raw,max],['?append@|QAEAAV12@PBDI@Z',raw,max])
    for(const [signature,...args] of [...range,...length]){
        const api=signature.replace('|',cls).replace('~',type)
        const expected=args.includes(max)?'length_error':'out_of_range'
        const {w,r,guest,put,get,host,symbols,execute,records,build,threads}=await dispatcher({now})
        result.wasm??=build
        assert.equal(result.wasm,build)
        const pc=symbols.get('msvcp71.dll!'+api)
        assert(pc,api)
        assert(await execute('msvcp71.dll'))
        const sp=0xefffe00,ret=0xfdfff00,filter=0x401080
        w.enter(symbols.get('kernel32.dll!SetUnhandledExceptionFilter'),sp)
        put(sp,ret);put(sp+4,filter)
        assert.equal(w.run(step,threads.id),1);host()
        assert.equal(r[8],ret)
        const bytes=Buffer.from('abc\0',type==='D'?'latin1':'utf16le')
        guest.set(bytes,raw)
        for(const p of [self,other]){
            guest.set(bytes,p+4);put(p+20,3);put(p+24,type==='D'?15:7)
        }
        const before=guest.slice(self,other+28)
        w.enter(pc,sp);put(sp,ret);r[1]=signature.startsWith('??0')?out:self
        args.forEach((arg,i)=>put(sp+4+i*4,arg))
        for(let i=0;r[8]!==filter&&i<200000;i++){
            const status=w.run(step,threads.id)
            if(!status)continue
            assert.equal(status,1,api)
            host()
        }
        assert.equal(r[8],filter,api)
        const rec=get(get(r[4]+4)),types=get(get(rec+28)+12)
        assert.deepEqual([get(rec),get(rec+4),get(rec+16),get(rec+20),get(types)],
            [0xe06d7363,1,3,0x19930520,3])
        const start=get(get(types+4)+4)+8
        assert.equal(Buffer.from(guest.subarray(start,guest.indexOf(0,start))).toString(),'.?AV'+expected+'@std@@',api)
        assert.deepEqual(guest.slice(self,other+28),before,api)
        r[0]=1;r[8]=get(r[4]);r[4]+=8
        await execute('BF2.exe',true)
        assert.equal(records.at(-1).reason,'exit')
        assert.equal(records.at(-1).exitCode>>>0,0xe06d7363)
        result.entries[api]={words:args.length,expected}
    }
}
console.log(JSON.stringify(result))
