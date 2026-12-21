import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
const {guestExports}=await import(pathToFileURL(resolve(process.argv[2],'tests/guest_exports.mjs')))
const {invoke,run,report,p,q,out,tmp,get,guest,image,view,put}=await guestExports('msvcp71.dll',Number(process.argv[3]))
const checks={}
const member=(self,name,...args)=>invoke(name,'thiscall',self,...args)
const npos=0xffffffff
for(const type of ['D','G']){
    const wide=type==='G',traits='U?$char_traits@'+type+'@std@@V?$allocator@'+type
    const cls='?$basic_string@'+type+traits+'@2@@std@@'
    const text=s=>{guest.set(Buffer.from(s+'\0',wide?'utf16le':'latin1'),tmp);return tmp}
    const call=(sig,...args)=>member(p,sig.replaceAll('|',cls).replace('~',type),...args)
    function check(sig,expected,...args){
        const name=sig.replaceAll('|',cls).replace('~',type)
        assert.equal(member(p,name,...args),expected,name)
        checks[name]=sig.startsWith('?compare')?'empty precedes nonempty':expected===npos?'npos':'empty string boundary'
    }
    call('??0|QAE@XZ')
    member(q,'??0'+cls+'QAE@PB'+type+'@Z',text('z'))
    check('?max_size@|QBEIXZ',wide?0x7ffffffe:0xfffffffe)
    check('?c_str@|QBEPB~XZ',p+4)
    assert.equal(get(p+4)&(wide?65535:255),0)
    check('?compare@|QBEHABV12@@Z',npos,q)
    for(const method of ['find','rfind'])check('?'+method+'@|QBEIPB~I@Z',npos,text('z'),npos)
    if(wide){
        check('?find@|QBEIABV12@I@Z',npos,q,npos)
        for(const method of ['find','rfind','find_last_of'])check('?'+method+'@|QBEIGI@Z',npos,122,npos)
    }else{
        for(const method of ['find','rfind','find_first_of','find_first_not_of'])
            check('?'+method+'@|QBEIPBDII@Z',npos,text('z'),npos,1)
        for(const method of ['length','size'])check('?'+method+'@|QBEIXZ',0)
        for(const method of ['begin','end','rbegin','rend']){
            const it=method[0]==='r'?'?$reverse_iterator@Viterator@|@2@':'iterator@12@'
            check('?'+method+'@|QAE?AV'+it+'XZ',out,out)
            assert.equal(get(out),p+4)
        }
    }
    const prefix=op=>'??$?'+op+type+traits+'@1@@std@@YA_N'
    const param='ABV?$basic_string@'+type+traits+'@2@@0@'
    function compare(api,a,b,expected){
        assert.equal(invoke(api,'cdecl',0,a,b)&255,expected,api)
        checks[api]='empty string comparison'
    }
    for(const op of ['8','9']){
        compare(prefix(op)+param+'PB'+type+'@Z',p,text(''),+(op==='8'))
        compare(prefix(op)+param+'PB'+type+'@Z',p,text('z'),+(op==='9'))
        if(!wide)compare(prefix(op)+param+'0@Z',p,q,+(op==='9'))
    }
    if(!wide){
        compare(prefix('8')+'PBD'+param+'@Z',text(''),p,1)
        compare(prefix('M')+param+'0@Z',p,q,1)
        compare(prefix('O')+param+'0@Z',p,q,0)
    }
    // Promote out of small-string storage and exercise aliasing during edits.
    const long='abcdefgh'.repeat(4)
    for(const sig of ['??4|QAEAAV01@PB~@Z','??4|QAEAAV01@ABV01@@Z','??Y|QAEAAV01@ABV01@@Z']){
        const arg=sig.includes('PB')?text(long):p
        const name=sig.replaceAll('|',cls).replace('~',type)
        assert.equal(member(p,name,arg),p)
        const expected=sig.startsWith('??Y')?long+long:long
        assert.equal(get(p+20),expected.length)
        const addr=call('?c_str@|QBEPB~XZ'),bytes=Buffer.from(expected+'\0',wide?'utf16le':'latin1')
        assert.deepEqual(Buffer.from(guest.subarray(addr,addr+bytes.length)),bytes)
        checks[name]=sig.includes('PB')?'heap storage':'self alias'
    }
    call('?clear@|QAEXXZ')
    assert.equal(get(p+20),0)
    assert.equal(get(call('?c_str@|QBEPB~XZ'))&(wide?65535:255),0)
    checks['?clear@'+cls+'QAEXXZ']='clear heap string'
    member(q,'??1'+cls+'QAE@XZ')
    call('??1|QAE@XZ')
}

const traits='DU?$char_traits@D@std@@',alloc=traits+'V?$allocator@D@2@@'
const str='?$basic_string@'+alloc
const stream=kind=>'?$basic_'+kind+'stringstream@'+alloc+'std@@'
const input='?$basic_istream@'+traits+'@std@@',output='?$basic_ostream@'+traits+'@std@@'
const base=()=>p+get(get(p)+4)
const stateName='?rdstate@ios_base@std@@QBEHXZ'
const state=()=>run(stateName,image.base+image.exports.find(([,s])=>s===stateName)[0],[],base(),'thiscall')
function start(kind){
    guest.fill(0,p,p+256)
    assert.equal(member(p,'??0'+stream(kind)+'QAE@H@Z',kind?2:3,1),p)
    assert.equal(state(),0)
}
const finish=kind=>member(p,'??_D'+stream(kind)+'QAEXXZ')
for(const [name,args,expected] of [
    ['?peek@'+input+'QAEHXZ',[],npos],
    ['?get@'+input+'QAEHXZ',[],npos],
    ['?get@'+input+'QAEAAV12@AAD@Z',[tmp],p],
    ['?getline@'+input+'QAEAAV12@PADH@Z',[tmp,4],p],
    ['?getline@'+input+'QAEAAV12@PADHD@Z',[tmp,4,58],p],
    ['?putback@'+input+'QAEAAV12@D@Z',[65],p],
    ...['G','H','I','K','M','N','_N'].map(t=>['??5'+input+'QAEAAV01@AA'+t+'@Z',[tmp],p])
]){
    start('')
    guest.fill(0xaa,tmp,tmp+12)
    assert.equal(member(p,name,...args),expected,name)
    assert.notEqual(state(),0,name)
    if(name.startsWith('?getline'))assert.equal(guest[tmp],0)
    assert(guest.subarray(tmp+1,tmp+12).every(x=>x===0xaa))
    if(!name.startsWith('?getline'))assert.equal(guest[tmp],0xaa)
    assert.equal(member(p,'?_Ipfx@'+input+'QAE_N_N@Z',1)&255,0)
    checks[name]='empty input sets stream state '+state()
    checks['?_Ipfx@'+input+'QAE_N_N@Z']='false on failed input'
    finish('')
}
for(const type of ['F','G','H','I','J','K','M','N','_N','_K','PBX','D','E','PBD','PBE']){
    start('o')
    member(base(),'?clear@ios_base@std@@QAEXH_N@Z',2,0)
    assert.equal(state(),2)
    guest.set(Buffer.from('abc\0'),tmp)
    const arg=type.startsWith('PB')?tmp:1
    let name
    if(['D','E','PBD','PBE'].includes(type)){
        name='??$?6U?$char_traits@D@std@@@std@@YAAAV?$basic_ostream@'+traits+'@0@AAV10@'+type+'@Z'
        assert.equal(invoke(name,'cdecl',0,p,arg),p)
    }else{
        name='??6'+output+'QAEAAV01@'+type+'@Z'
        assert.equal(member(p,name,arg,...(['N','_K'].includes(type)?[1]:[])),p)
    }
    const suffix='?_Osfx@'+output+'QAEXXZ',flush='?flush@'+output+'QAEAAV12@XZ'
    member(p,suffix)
    assert.equal(member(p,flush),p)
    assert(state()&2)
    assert.equal(member(p,'?str@'+stream('o')+'QBE?AV'+str+'2@XZ',out),out)
    assert.equal(get(out+20),0)
    member(out,'??1'+str+'std@@QAE@XZ')
    for(const api of [name,suffix,flush])checks[api]='failed output retains failbit and writes nothing'
    finish('o')
}

function auxiliary(self,name,...args){
    const [offset]=image.exports.find(([,api])=>api===name)
    return run(name,image.base+offset,args,self,'thiscall')
}
for(const type of ['D','G']){
    const wide=type==='G',result=wide?'G':'H',eof=wide?65535:npos
    const buf='?$basic_streambuf@'+type+'U?$char_traits@'+type+'@std@@@std@@'
    guest.fill(0,p,p+96)
    assert.equal((wide?auxiliary:member)(p,'??0'+buf+'IAE@XZ'),p)
    guest.fill(0xaa,tmp,tmp+8)
    for(const op of ['sgetc','sbumpc','snextc','sputc']){
        const write=op==='sputc'
        const api='?'+op+'@'+buf+'QAE'+result+(write?type+'@Z':'XZ')
        const value=member(p,api,...(write?[65]:[]))
        assert.equal(wide?value&65535:value,eof,api)
        checks[api]='EOF without backing storage'
    }
    if(!wide){
        for(const [op,sig,expected,args] of [
            ['xsgetn','MAEHPADH@Z',0,[tmp,4]],['xsputn','MAEHPBDH@Z',0,[tmp,4]],
            ['showmanyc','MAEHXZ',0,[]],['uflow','MAEHXZ',npos,[]],
            ['sync','MAEHXZ',0,[]],['setbuf','MAEPAV12@PADH@Z',p,[0,0]]
        ]){
            const api='?'+op+'@'+buf+sig
            assert.equal(member(p,api,...args),expected,api)
            checks[api]='unbuffered return '+(expected===p?'self':expected)
        }
    }
    assert(guest.subarray(tmp,tmp+8).every(x=>x===0xaa))
    auxiliary(p,'??1'+buf+'UAE@XZ')
}
for(const op of ['setiosflags','setprecision','setw']){
    const api='?'+op+'@std@@YA?AU?$_Smanip@H@1@H@Z'
    let fn
    for(const n of [0,-1,-2147483648,2147483647]){
        put(p+8,123)
        assert.equal(invoke(api,'cdecl',0,p,n),p)
        fn??=get(p)
        assert(fn>=image.base&&fn<image.base+image.size)
        assert.deepEqual([get(p),get(p+4)|0,get(p+8)],[fn,n,123])
    }
    checks[api]='signed limits retained'
}
for(const [op,suffix] of [
    ['?DM','0@Z'],['?GM','0@Z'],['?GM','@Z'],['?HM','0@Z'],['?KM','ABM@Z'],
    ['pow@M','ABM@Z'],['sqrt@M','@Z']
]){
    const api='??$'+op+'@std@@YA?AV?$complex@M@0@ABV10@'+suffix
    for(const [i,x] of [NaN,NaN,2,1].entries())view.setFloat32(q+4*i,x,true)
    put(out+8,123)
    assert.equal(invoke(api,'cdecl',0,out,q,...(suffix==='@Z'?[]:[q+8])),out)
    assert.equal(get(out+8),123)
    assert(Number.isNaN(view.getFloat32(out,true))&&Number.isNaN(view.getFloat32(out+4,true)),api)
    checks[api]='two NaN components propagate'
}
console.log(JSON.stringify({...report(),checks}))
