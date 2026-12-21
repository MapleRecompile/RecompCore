// Exercise failed streams through public VC7 imports and inspect their virtual base.
import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
const {guestExports}=await import(pathToFileURL(resolve(process.argv[2],'tests/guest_exports.mjs')))
const {invoke,run,report,p,m,out,tmp,get,guest,image,put}=await guestExports('msvcp71.dll',Number(process.argv[3]))
const checks={}
const addr=name=>image.base+image.exports.find(([,s])=>s===name)[0]
const member=(self,name,...args)=>invoke(name,'thiscall',self,...args)
const cdecl=(name,...args)=>invoke(name,'cdecl',0,...args)
const ios=ptr=>ptr+get(get(ptr)+4)
const state=()=>run('rdstate',addr('?rdstate@ios_base@std@@QBEHXZ'),[],ios(p),'thiscall')
const clear='?clear@ios_base@std@@QAEXH_N@Z'
const ws='?ws@std@@YAAAV?$basic_istream@DU?$char_traits@D@std@@@1@AAV21@@Z'
const endl='?endl@std@@YAAAV?$basic_ostream@DU?$char_traits@D@std@@@1@AAV21@@Z'
const mark=(detail,...names)=>{for(const name of names)checks[name]=detail}

for(const [type,kind,mode,seed] of [['D','i',1,true],['D','o',2,false],['D','',3,false],['D','',3,true],['G','',3,true]]){
    const wide=type==='G'
    const traits=type+'U?$char_traits@'+type+'@std@@'
    const alloc=traits+'V?$allocator@'+type+'@2@@'
    const str='?$basic_string@'+alloc
    const stream='?$basic_'+kind+'stringstream@'+alloc+'std@@'
    const input='?$basic_istream@'+traits+'@std@@',output='?$basic_ostream@'+traits+'@std@@'
    const ctor='??0'+stream+'QAE@'+(seed?'ABV'+str+'1@':'')+'H@Z'
    const dtor='??_D'+stream+'QAEXXZ'
    guest.fill(0,p,p+256)
    put(p+256,123)
    const init='??0'+str+'std@@QAE@XZ',destroy='??1'+str+'std@@QAE@XZ'
    assert.equal(member(out,init),out)
    assert.equal(get(out+20),0)
    assert.equal(member(p,ctor,...(seed?[out]:[]),mode,1),p)
    assert.equal(state(),0)
    const base=ios(p)
    const widen='?widen@?$basic_ios@'+traits+'@std@@QBE'+type+'D@Z'
    for(const x of [0,127])assert.equal(member(base,widen,x)&(wide?65535:255),wide&&x===0?65535:x)
    mark(wide?'NUL yields WEOF, DEL preserved':'NUL and DEL preserved',widen)
    member(base,clear,2,0)
    assert.equal(state(),2)
    if(kind!=='o'){
        const prefix='?_Ipfx@'+input+'QAE_N_N@Z'
        assert.equal(member(p,prefix,0)&255,0)
        if(wide)mark('false on failed input',prefix)
        if(kind==='i'){
            const op='??5'+input+'QAEAAV01@P6AAAV01@AAV01@@Z@Z'
            const extract='??$?5'+traits+'@std@@YAAAV?$basic_istream@'+traits+'@0@AAV10@AAD@Z'
            assert.equal(member(p,op,addr(ws)),p)
            assert.equal(cdecl(ws,p),p)
            put(tmp,0xabcdef)
            assert.equal(cdecl(extract,p,tmp),p)
            assert.equal(get(tmp),0xabcdef)
            assert(state()&2)
            mark('failed input retains state and leaves target untouched',ws,op,extract)
        }
    }
    if(kind==='o'||wide){
        const os=wide?p+8:p
        assert.equal(ios(os),base)
        if(!wide){
            const op='??6'+output+'QAEAAV01@P6AAAV01@AAV01@@Z@Z'
            assert.equal(member(os,op,addr(endl)),os)
            assert.equal(cdecl(endl,os),os)
            mark('no newline on failed output',endl,op)
        }
        const suffix='?_Osfx@'+output+'QAEXXZ',flush='?flush@'+output+'QAEAAV12@XZ'
        member(os,suffix)
        assert.equal(member(os,flush),os)
        assert(state()&2)
        if(wide)mark('failed output retains failbit',suffix,flush)
    }
    if(!wide&&kind!=='i'){
        if(!kind){
            const setter='?str@'+stream+'QAEXABV'+str+'2@@Z'
            member(p,setter,out)
            assert(state()&2)
            mark('empty replacement retains failbit',setter)
        }
        const getter='?str@'+stream+'QBE?AV'+str+'2@XZ'
        assert.equal(member(p,getter,m),m)
        assert.equal(get(m+20),0)
        member(m,destroy)
        mark('empty snapshot on failed stream',getter)
    }
    member(base,clear,0,0)
    assert.equal(state(),0)
    member(base,clear,2,0)
    assert.equal(state(),2)
    mark('failbit set and cleared',clear)
    member(p,dtor)
    assert.equal(get(p+256),123)
    mark('empty stream, teardown with failbit set and guard intact',ctor,dtor)
    member(out,destroy)
    mark('empty string construction and teardown',init,destroy)
}
// Empty locale slots and classification masks do not require an application locale.
for(const type of ['D','G']){
    const ctype='?$ctype@'+type+'@std@@'
    const cat='?_Getcat@'+ctype+'SAIPAPBVfacet@locale@2@@Z'
    assert.equal(cdecl(cat,0),2)
    put(tmp,0)
    assert.equal(cdecl(cat,tmp),2)
    const ptr=get(tmp)
    assert(ptr)
    assert.equal(cdecl(cat,tmp),2)
    assert.equal(get(tmp),ptr)
    mark('null output and repeated category query',cat)
    if(type==='G'){
        const test='?is@'+ctype+'QBE_NFG@Z'
        for(const value of [0,65,0xffff])assert.equal(member(ptr,test,0,value)&255,0)
        mark('empty mask rejects NUL, letter and WEOF',test)
    }
    const inc='?_Incref@facet@locale@std@@QAEXXZ'
    const drop='?_Decref@facet@locale@std@@QAEPAV123@XZ'
    for(let i=1;i<=3;i++){
        member(ptr,inc)
        assert.equal(get(ptr+4),i)
    }
    for(let i=2;i>=0;i--){
        assert.equal(run(drop,addr(drop),[],ptr,'thiscall'),i?0:ptr)
        assert.equal(get(ptr+4),i)
    }
    mark('release ownership only on final reference',inc)
    run('facet deleting destructor',get(get(ptr)),[1],ptr,'thiscall')
}
console.log(JSON.stringify({...report(),checks}))
