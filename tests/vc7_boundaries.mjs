import assert from 'node:assert/strict'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const {guestExports}=await import(pathToFileURL(resolve(process.argv[2],'tests/guest_exports.mjs')))
const {invoke,run,report,image,get,put,guest,p,q,m,out,tmp}=await guestExports('msvcp71.dll',Number(process.argv[3]))
const checks={}
function aux(self,api,...args){
    const [offset]=image.exports.find(([,s])=>s===api)
    return run(api,image.base+offset,args,self,'thiscall')
}
const call=(self,api,...args)=>invoke(api,'thiscall',self,...args)
const traits='DU?$char_traits@D@std@@'
const ios='?$basic_ios@'+traits+'@std@@',input='?$basic_istream@'+traits+'@std@@'
const output='?$basic_ostream@'+traits+'@std@@',buf='?$basic_streambuf@'+traits+'@std@@'
const state=base=>aux(base,'?rdstate@ios_base@std@@QBEHXZ')
const baseCtor='??0'+ios+'IAE@XZ',baseDtor='??1ios_base@std@@UAE@XZ'
const inputCtor='??0'+input+'QAE@PAV?$basic_streambuf@'+traits+'@1@_N1@Z'
guest.fill(0,p,p+256)
put(out,0);put(out+4,92);put(p,out)
const base=p+92
assert.equal(call(base,baseCtor),base)
assert.equal(call(p,inputCtor,0,0,0,0),p)
assert.equal(p+get(get(p)+4),base)
assert(state(base)&4)
call(base,baseDtor)
for(const api of [baseCtor,inputCtor,baseDtor])checks[api]='null stream buffer sets badbit, virtual base teardown'
const cls='?$basic_string@'+traits+'V?$allocator@D@2@@std@@'
const stream='?$basic_ostringstream@'+traits+'V?$allocator@D@2@@std@@'
const set='??4'+cls+'QAEAAV01@D@Z',at='??A'+cls+'QAEAADI@Z',swap='?swap@'+cls+'QAEXAAV12@@Z'
guest.set(Buffer.from('a'.repeat(32)+'\0'),tmp)
call(p,'??0'+cls+'QAE@PBD@Z',tmp)
call(q,'??0'+cls+'QAE@XZ')
const old=get(p+4)
call(p,swap,p)
assert.equal(get(p+4),old)
call(q,swap,p)
assert.equal(get(q+4),old)
assert.equal(get(p+20),0)
assert.equal(call(q,at,31),old+31)
assert.equal(call(q,set,0),q)
assert.equal(get(q+20),1)
assert.equal(get(call(q,at,0))&65535,0)
checks[set]='assign embedded NUL and verify terminator'
checks[at]='last valid character and embedded NUL'
checks[swap]='self swap and empty versus heap storage'
for(const obj of [q,p])call(obj,'??1'+cls+'QAE@XZ')
guest.fill(0,p,p+256)
call(p,'??0'+stream+'QAE@H@Z',2,1)
const os=p+get(get(p)+4)
call(os,'?clear@ios_base@std@@QAEXH_N@Z',2,0)
const apply='??6'+output+'QAEAAV01@P6AAAVios_base@1@AAV21@@Z@Z'
for(const [pc,bits] of [[0x4c4a60,0x800],[0x5b1330,0x2000]]){
    assert.equal(call(p,apply,pc),p)
    assert.equal(state(os),2)
    assert(aux(os,'?flags@ios_base@std@@QBEHXZ')&bits)
}
checks[apply]='guest manipulators update flags while failbit remains set'
const uncaught='?uncaught_exception@std@@YA_NXZ'
assert.equal(invoke(uncaught,'cdecl',0)&255,0)
checks[uncaught]='stream failbit alone is not an active C++ exception'
const loc='?getloc@ios_base@std@@QBE?AVlocale@2@XZ',drop='??1locale@std@@QAE@XZ'
const facet='?_Getfacet@locale@std@@QBEPBVfacet@12@I@Z'
const imbue='?imbue@'+buf+'MAEXABVlocale@2@@Z'
const category='?_Getcat@?$ctype@D@std@@SAIPAPBVfacet@locale@2@@Z'
put(tmp,0);assert.equal(invoke(category,'cdecl',0,tmp),2)
const custom=get(tmp)
assert(custom)
assert.equal(call(os,loc,m),m)
assert.equal(call(m,facet,1),0)
assert.equal(aux(m,'?_Addfac@locale@std@@QAEAAV12@PAVfacet@12@II@Z',custom,1,2),m)
assert.equal(call(m,facet,1),custom)
assert.equal(aux(os,'?imbue@ios_base@std@@QAE?AVlocale@2@ABV32@@Z',out,m),out)
assert.equal(call(out,facet,1),0)
call(out,drop)
call(m,drop)
assert.equal(call(os,loc,m),m)
assert.equal(call(m,facet,1),custom)
assert.equal(call(m,facet,0xffff),0)
const buffer=tmp+128
call(buffer,'??0'+buf+'IAE@XZ')
const previous=get(buffer+56)
call(buffer,imbue,m)
assert.equal(get(buffer+56),previous)
aux(buffer,'??1'+buf+'UAE@XZ')
call(p,'??_D'+stream+'QAEXXZ')
assert.equal(call(m,facet,1),custom)
call(m,drop)
for(const api of [loc,facet,imbue,drop])checks[api]='custom ctype facet, absent slot, streambuf callback and locale lifetime across teardown'
console.log(JSON.stringify({...report(),checks}))
