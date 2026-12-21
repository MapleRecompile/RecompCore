import assert from 'node:assert/strict'
import {coreZoneOffset,coreLocalCalendar,coreEnvironment,coreLdexp,coreFrexp,coreModf,coreStreamWrite,coreScan,coreReadByte,coreSetBuffer,coreDrain} from '../web/crt.mjs'

for(const x of [0,-0,1,-1,Number.MIN_VALUE,-Number.MIN_VALUE,Number.MAX_VALUE,
    2**-1022,2**-1022-Number.MIN_VALUE,1-Number.EPSILON/2,Infinity,-Infinity,NaN]){
    const [mantissa,exponent]=coreFrexp(x)
    if(x&&Number.isFinite(x))assert(Math.abs(mantissa)>=0.5&&Math.abs(mantissa)<1)
    assert.equal(coreLdexp(mantissa,exponent),x)
}
assert.equal(coreLdexp(Number.MIN_VALUE,1074),1)
assert.equal(coreLdexp(Number.MAX_VALUE,-2046),2**-1022)
assert.equal(coreLdexp(2**1023,-2098),0)
assert.equal(coreLdexp(1.5*2**1023,-2098),Number.MIN_VALUE)
assert.equal(coreLdexp(-1,-2147483648),-0)
assert.equal(coreLdexp(-Number.MIN_VALUE,2147483647),-Infinity)
assert.equal(coreLdexp(-0,2147483647),-0)
assert.equal(coreLdexp(Infinity,-2147483648),Infinity)
for(const [x,i,f] of [[-0,-0,-0],[-2,-2,-0],[-0.5,-0,-0.5],[2.75,2,0.75],
    [Infinity,Infinity,0],[-Infinity,-Infinity,-0],[NaN,NaN,NaN]])
    assert.deepEqual(coreModf(x),[i,f])

let errno=0
const error=n=>{errno=n}
const bytes=Uint8Array.of(1,2,3)
const stream={stream:true,f:{}}
assert.equal(coreStreamWrite({},null,bytes,error),false)
assert.equal(errno,9)
for(const [win32Error,expected] of [[5,13],[6,9],[8,12],[112,28],[123,5]]){
    stream.error=false
    const fs={write(){throw Object.assign(Error('file error'),{win32Error})}}
    assert.equal(coreStreamWrite(fs,stream,bytes,error),false)
    assert.equal(errno,expected)
    assert(stream.error)
}
assert.throws(()=>coreStreamWrite({write(){throw Error('unexpected')}},stream,bytes,error),/unexpected/)
assert(coreStreamWrite({write(h,data){assert.equal(h,stream);assert.equal(data,bytes)}},stream,bytes,error))
assert(stream.error)

for(const invalid of [{A:'1',a:'2'},{'A=B':'x'},{x:'\0'},{x:3},{'':'x'}])
    assert.throws(()=>coreEnvironment(invalid),/invalid guest environment/)
assert.equal(coreZoneOffset('UTC0'),0)
assert.equal(coreZoneOffset('IST-5:30'),-19800)
assert.equal(coreZoneOffset('ABC+3:01:05'),10865)
for(const invalid of ['PST8PDT','UTC24','UTC0:60',''])assert.equal(coreZoneOffset(invalid),null)
assert.deepEqual(coreLocalCalendar(0,3600),[0,0,23,31,11,69,3,364,0])
assert.deepEqual(coreLocalCalendar(Date.UTC(2024,1,29,17)/1000,-28800),[0,0,1,1,2,124,5,60,0])

import {coreDllOnExit} from '../web/crt.mjs'
{
    const guest=new Uint8Array(128),view=new DataView(guest.buffer)
    const get=p=>view.getUint32(p,true),put=(p,v)=>view.setUint32(p,v,true)
    const live=new Map([[64,16]])
    put(4,64);put(8,68);put(64,123)
    const before=guest.slice()
    const heap={get,put,live,alloc:()=>0,retire:()=>assert.fail('released on failure')}
    assert.equal(coreDllOnExit(guest,456,4,8,heap),0)
    assert.deepEqual(guest,before)
    assert(live.has(64))
    heap.alloc=n=>{assert.equal(n,8);return 96}
    heap.retire=p=>{assert.equal(p,64);assert(live.delete(p))}
    assert.equal(coreDllOnExit(guest,456,4,8,heap),456)
    assert.deepEqual([4,8,96,100].map(get),[96,104,123,456])
    assert(!live.size)
}

import {coreStringSearch,coreStringSpan,coreStringCopy,coreWideLength,coreLocaleConvert} from '../web/crt.mjs'
{
    const bytes=new Uint8Array(new ArrayBuffer(48),4,36)
    const data=new DataView(bytes.buffer,bytes.byteOffset,bytes.length)
    bytes.set([0xc3,0xa9,0xff,0xff,0x41,0],1)
    bytes.set([0xff,0x41,0],9)
    assert.equal(coreStringSearch(bytes,1,9),4)
    assert.equal(coreStringSearch(bytes,1,11),1)
    assert.equal(coreStringSpan(bytes,1,9,false),2)
    assert.equal(coreStringSpan(bytes,3,9,true),3)
    bytes.set([7,8],34)
    const before=bytes.slice()
    assert.throws(()=>coreStringCopy(bytes,34,9),/destination/)
    assert.throws(()=>coreStringCopy(bytes,17,34),/unterminated/)
    assert.throws(()=>coreStringSearch(bytes,34,9),/unterminated/)
    assert.throws(()=>coreStringSpan(bytes,34,9,false),/unterminated/)
    assert.deepEqual(bytes,before)
    assert.equal(coreStringCopy(bytes,17,34,true,2),17)
    assert.deepEqual([...bytes.slice(17,20)],[7,8,0])
    assert.equal(coreStringCopy(bytes,17,34,true,0),17)
    const fail=()=>assert.fail()
    assert.equal(coreLocaleConvert(data,21,1,6,false,fail),5)
    assert.equal(coreWideLength(data,21),5)
    assert.equal(coreLocaleConvert(data,0,21,0,true,fail),5)
    assert.throws(()=>coreLocaleConvert(data,35,1,1,false,fail),RangeError)
    assert.throws(()=>coreLocaleConvert(data,36,21,1,true,fail),RangeError)
}

import {coreParseInteger,coreStringCase,coreStringDup} from '../web/crt.mjs'
{
    const buf=Uint8Array.of(0,65,0xff,0,65,66,67)
    const fail=()=>assert.fail()
    for(const allocate of [()=>0,()=>{throw Error('heap exhausted 3')}]){
        let code
        assert.equal(coreStringDup(buf,1,allocate,n=>code=n),0)
        assert.equal(code,12)
    }
    assert.throws(()=>coreStringDup(buf,4,fail,fail),/unterminated/)
    assert.throws(()=>coreStringCase(buf,4,false),/unterminated/)
    assert.deepEqual([...buf],[0,65,255,0,65,66,67])
    for(const bits of [32,64])for(const signed of [true,false]){
        const top=1n<<BigInt(bits-Number(signed))
        for(let base=2;base<=36;base++){
            for(const n of [0n,1n,top-1n,top,top+1n,-1n,-top,-top-1n]){
                const token=n.toString(base).toUpperCase()
                const overflow=n>=top||n<(signed?-top:1n-top)
                let code=0
                const result=coreParseInteger(Buffer.from(' '+token+'!'),1,base,signed,bits,v=>code=v)
                assert.equal(result.end,token.length+1)
                assert.equal(code,overflow?34:0)
                const expected=overflow?(signed&&n<0n?-top:top-1n):n
                assert.equal(result.value,BigInt.asUintN(bits,expected))
            }
        }
    }
}

import {coreUnaryMath} from '../web/crt.mjs'
for(const [name,x,expected,code] of [
    ['sqrt',-1,NaN,33],['sqrt',-0,-0,123],['log',0,-Infinity,34],
    ['log',-2,NaN,33],['acos',2,NaN,33],['asin',NaN,NaN,123],
    ['exp',1000,Infinity,34],['exp',Infinity,Infinity,123],
    ['sin',Infinity,NaN,33],['cos',0,1,123],['tan',-0,-0,123]
]){
    let error=123
    assert.equal(coreUnaryMath(name,x,n=>error=n),expected)
    assert.equal(error,code)
}

import {coreCrtClock} from '../web/crt.mjs'
{
    const buf=new Uint8Array(16).fill(0xcc)
    const view=new DataView(buf.buffer)
    let err=0
    const clock=(api,ms,west,ptr=4)=>coreCrtClock(view,api,ptr,ms,west,n=>err=n)
    clock('_ftime',2147483647999,-19800)
    assert.deepEqual([...buf.slice(4)],[255,255,255,127,231,3,182,254,0,0,204,204])
    assert.equal(err,0)
    const saved=buf.slice()
    clock('_ftime',2147483648000,0)
    assert.equal(err,34)
    clock('_ftime',1000,0,5)
    assert.equal(err,22)
    assert.deepEqual(buf,saved)
    clock('_strdate',Date.UTC(2024,2,1),3600)
    assert.equal(Buffer.from(buf.slice(4,13)).toString(),'02/29/24\0')
    clock('_strtime',0,-19800)
    assert.equal(Buffer.from(buf.slice(4,13)).toString(),'05:30:00\0')
}

import {coreMakeTime,coreAsciiTime,coreDecimal64,coreByteClass,coreCrtPosition} from '../web/crt.mjs'
for(const zone of [0,8*3600,-19800,20700]){
    for(const seconds of [0,1,86399,86400,951782400,0x7fffffff]){
        const fields=coreLocalCalendar(seconds,zone)
        assert.deepEqual(coreMakeTime(fields,zone),{seconds,calendar:fields})
        assert.equal(coreAsciiTime(fields).length,25)
    }
}
assert.equal(coreMakeTime([0,0,0,1,0,70],-1),null)
assert.equal(coreMakeTime([8,14,3,19,0,138],0),null)
assert.equal(coreAsciiTime([0,0,0,1,0,70,7]),null)
assert.equal(coreAsciiTime([0,0,0,1,0,70,4]),'Thu Jan  1 00:00:00 1970\n')
for(let c=0;c<256;c++){
    const printable=!!coreByteClass('isprint',c)
    assert.equal(printable,c>=32&&c<127)
    assert.equal(!!coreByteClass('isgraph',c),c>=33&&c<127)
    assert.equal(!!coreByteClass('iscntrl',c),c<32||c===127)
    assert.equal(!!coreByteClass('ispunct',c),printable&&!/[A-Za-z0-9 ]/.test(String.fromCharCode(c)))
}
for(const wide of [false,true]){
    let code
    const truncated=Uint8Array.of(0,49,0,50)
    assert.equal(coreDecimal64(truncated,wide?1:3,wide,n=>code=n),0n)
    assert.equal(code,22)
}
{
    const h={pos:1,eof:true,f:{size:0x100000000}}
    let code
    const seek=(d,o,n=false)=>coreCrtPosition(h,d,o,n,c=>code=c)
    for(const [delta,origin,narrow] of [[-2n,1,false],[0n,3,false],[1n<<53n,0,false],[0n,2,true]]){
        assert.equal(seek(delta,origin,narrow),-1)
        assert.equal(code,22)
        assert.equal(h.pos,1)
        assert(h.eof)
    }
    assert.equal(seek(1n,2),0x100000001)
    assert(!h.eof)
    assert.equal(seek(-0x100000001n,1),0)
}

import {coreStrftime,coreCalendarNames,coreCrtErrorText} from '../web/crt.mjs'
{
    const memory=new Uint8Array(512),out=192
    const fields=[7,5,13,29,1,124,4,59,0]
    let error
    const render=(fmt,expected,tm=fields)=>{
        memory.set(Buffer.from(fmt+'\0','latin1'),8)
        memory.fill(0xcc,out)
        const n=coreStrftime(memory,out,expected.length+1,8,tm,x=>error=x)
        assert.equal(n,expected.length)
        assert.equal(Buffer.from(memory.slice(out,out+n)).toString('latin1'),expected)
        assert.equal(memory[out+n],0)
        assert.equal(memory[out+n+1],0xcc)
    }
    render('%#x %X','Thursday, February 29, 2024 13:05:07')
    render('%c %I %p %#S %j','02/29/24 13:05:07 01 PM 7 060')
    render('é %W %U %w %y','é 01 00 1 24',[0,0,0,1,0,124,1,0,0])
    render('%W %U %w','00 01 0',[0,0,0,1,0,123,0,0,0])
    render('','')
    assert.equal(error,undefined)
    render('%Q','')
    assert.equal(error,22)
    assert.equal(coreCalendarNames(false).split(':')[7],'Wed')
    assert.equal(coreCalendarNames(true).split(':')[24],'December')
    assert.equal(coreCrtErrorText(13),'Permission denied')
}

import {coreCrtGlobals} from '../web/crt.mjs'
for(const Type of [ArrayBuffer,SharedArrayBuffer]){
    const guest=new Uint8Array(new Type(2060)).fill(0x5a)
    const view=new DataView(guest.buffer)
    const put=(p,v)=>view.setUint32(p,v,true)
    const get=p=>view.getInt32(p,true)
    const read=p=>new TextDecoder().decode(guest.subarray(p,guest.indexOf(0,p)))
    for(const base of [0,3,16])assert.throws(()=>coreCrtGlobals(guest,base,put))
    const {slots:s,update}=coreCrtGlobals(guest,8,put)
    assert.equal(get(s._sys_nerr),43)
    for(let i=0;i<=43;i++)assert.equal(read(get(s._sys_errlist+4*i)),coreCrtErrorText(i))
    for(const [tz,offset] of [['ABC+3:01:05',10865],['IST-5:30',-19800],['UTC0',0]]){
        assert.equal(update(tz),offset)
        assert.equal(get(s._timezone),offset)
        assert.equal(get(s._daylight),0)
        assert.equal(read(get(s._tzname)),tz.slice(0,3))
        assert.equal(read(get(s._tzname+4)),'')
    }
    assert.equal(update('',2025),null)
    const offsets=[0,6].map(m=>new Date(2025,m,1).getTimezoneOffset())
    assert.equal(get(s._timezone),Math.max(...offsets)*60)
    assert.equal(get(s._daylight),+(offsets[0]!==offsets[1]))
    assert(read(get(s._tzname)))
    assert.equal(guest[7],0x5a)
    assert.equal(guest[2056],0x5a)
}

import {coreCrtThreads,coreCrtExit} from '../web/crt.mjs'
{
    const handles=new Map(),words=new Map(),tasks=[]
    let poll,errno
    const scheduler={
        id:1,
        create(entry,arg,size,suspended){
            if(size>4096)return null
            const t={kind:'thread',id:tasks.length+2,entry,arg,suspended}
            tasks.push(t)
            return t
        },
        block(test){poll=test}
    }
    const crt=coreCrtThreads(scheduler,handles,()=>tasks.length+100,
        (p,n)=>words.set(p,n),(p,n)=>p>0&&p<=1000-n,n=>{errno=n})
    assert.equal(crt.begin(false,0,0,0,0,0,0),0xffffffff)
    assert.equal(errno,22)
    assert.equal(crt.begin(true,100,8192,0,0,16,0),0)
    assert.equal(errno,11)
    assert.equal(words.size,0)
    const h=crt.begin(true,100,4096,12,4,16,0)
    assert.equal(words.get(16),2)
    assert.equal(handles.get(h).suspended,true)
    const auto=crt.begin(false,100,0,0,0,0,0)
    crt.lock(4);crt.lock(4)
    scheduler.id=2;crt.lock(4)
    assert.equal(poll(2),undefined)
    scheduler.id=1;crt.unlock(4)
    assert.equal(poll(2),undefined)
    crt.exit(1)
    assert.equal(poll(2),0)
    crt.unlock(4);assert.equal(errno,1)
    crt.exit(2);crt.exit(3)
    assert(handles.has(h) && !handles.has(auto) && handles.size===1)
}
{
    const callbacks=[11,22],events=[],files=new Map([[1,{stream:true,id:7}],[2,{id:8}]])
    const invoke=(pc,args,next,cdecl)=>{
        assert(cdecl && !args.length)
        events.push(pc)
        if(pc===22)callbacks.push(33)
        next()
    }
    coreCrtExit(callbacks,invoke,files,h=>events.push(h.id),()=>events.push('exit'))
    assert.deepEqual(events,[22,33,11,7,'exit'])
    assert.equal(callbacks.length,0)
}

import {coreCrtExceptions} from '../web/crt.mjs'
{
    const guest=new Uint8Array(512),view=new DataView(guest.buffer)
    const get=p=>view.getUint32(p,true),put=(p,v)=>view.setUint32(p,v,true)
    const released=[]
    let next=256
    const ops=coreCrtExceptions(guest,16,get,put,()=>next,p=>released.push(p),1000,1024)
    ops.initialize()
    guest.set([65,66,0],120)
    put(96,120)
    assert.equal(ops.indirect(128,96),128)
    assert.equal(get(get(128)+4),1000)
    assert.equal(ops.what(128),256)
    next=0
    ops.copy(144,1,128)
    assert.equal(ops.what(144),48)
    assert.equal(ops.deleting(144,1,0),144)
    assert.deepEqual(released,[])
    ops.destroy(128,0)
    assert.deepEqual(released,[256])
    put(156,2)
    ops.construct(160,0,0,0)
    ops.construct(172,0,0,0)
    for(const [p,v] of [[164,208],[168,1],[176,212],[180,1]])put(p,v)
    assert.equal(ops.deleting(160,0,2),156)
    assert.deepEqual(released,[256,212,208])
    put(156,0xffffffff)
    assert.throws(()=>ops.deleting(160,0,3),/invalid CRT object/)
    assert.throws(()=>ops.copy(136,0,504),/invalid CRT object/)
    assert.throws(()=>ops.what(0),/invalid CRT object/)
    guest[511]=42
    assert.throws(()=>ops.construct(160,1,511,1),/unterminated/)
}

for(const Memory of [ArrayBuffer,SharedArrayBuffer]){
    const guest=new Uint8Array(new Memory(256)),view=new DataView(guest.buffer)
    function scan(src,fmt,...slots){
        let pos=0
        const n=coreScan(guest,view,fmt,i=>slots[i-2],()=>pos<src.length?src.charCodeAt(pos++):-1,
            ()=>pos,p=>{pos=p},error)
        return [n,pos]
    }
    assert.deepEqual(scan('  -42%xy?','%hd%%%2c%n',8,12,16),[2,8])
    assert.equal(view.getInt16(8,true),-42)
    assert.equal(view.getUint32(16,true),8)
    assert.equal(view.getUint16(12,true),0x7978)
    assert.deepEqual(scan('0xffffffffffffffff','%I64x',8),[1,18])
    assert.equal(view.getBigInt64(8,true),-1n)
    assert.deepEqual(scan('foo bar 1e-5','%*s %[^ ] %lf',8,16),[2,12])
    assert.equal(view.getFloat64(16,true),1e-5)
    assert.deepEqual(scan(' 9z','%d%d',8,12),[1,2])
    assert.deepEqual(scan('','%s',8),[-1,0])
    assert.deepEqual(scan('xxx','%s',254),[-1,3])
    assert.equal(errno,22)
    assert.throws(()=>scan('x','%[x',8),/unterminated/)
    const raw=[13,10,13,65,26,66]
    const fs={readByte:h=>raw[h.pos++]??-1,write(){throw Object.assign(Error(),{win32Error:112})}}
    const h={stream:true,f:{},pos:0,text:true}
    assert.deepEqual(raw.slice(0,4).map(()=>coreReadByte(fs,h)),[10,13,65,-1])
    assert.equal(h.pos,4)
    assert.equal(coreSetBuffer(fs,h,guest,252,0,8,error),-1)
    assert.equal(coreSetBuffer(fs,h,guest,0,0,8,error),0)
    assert(coreStreamWrite(fs,h,bytes,error,guest))
    assert.equal(coreDrain(fs,h,guest,error),false)
    assert.equal(errno,28)
    assert.equal(h.error,true)
    assert.equal(h.pending,0)
}

import {coreTempName} from '../web/crt.mjs'
{
    const state={cwd:'D:/BF2'}
    const next=(tmp,dir,prefix)=>coreTempName(state,tmp,dir,prefix,
        p=>p!=='absent',p=>p.endsWith('000001'),error)
    assert.equal(next('T:/','D:/BF2','tmp'),'T:\\tmp000002')
    assert.equal(next('absent','D:/BF2','x'),'D:/BF2\\x000003')
    assert.equal(next('T:/','D:/BF2','x'.repeat(256)),null)
    assert.equal(errno,34)
}

import {coreMathCallback,coreTimeNames,coreIsTimeNames} from '../web/crt.mjs'
for(const Memory of [ArrayBuffer,SharedArrayBuffer]){
    const view=new DataView(new Memory(2048),16,2000)
    const live=new Map(),stack=[]
    let next=32
    const alloc=n=>{const p=next;next+=Math.ceil(n/8)*8;live.set(p,n);return p}
    const release=p=>assert(live.delete(p))
    const table=coreTimeNames(view,alloc)
    assert(coreIsTimeNames(view,table,live.get(table)))
    assert(!coreIsTimeNames(view,table,live.get(table)-1))
    assert.equal(coreTimeNames(view,()=>0),0)
    view.setUint8(view.getUint32(table,true),0)
    assert(!coreIsTimeNames(view,table,live.get(table)))
    release(table)
    const callback=(pc,[p],resume,cdecl)=>{
        assert.equal(pc,17)
        assert(cdecl&&live.has(p))
        stack.push({p,resume})
    }
    const values=[]
    const invoke=(name,x,result,code)=>coreMathCallback(view,alloc,release,callback,17,name,x,0,result,code,
        (v,error)=>values.push([v,error]))
    invoke('sqrt',-1,NaN,33)
    invoke('exp',1000,Infinity,34)
    const inner=stack.pop(),outer=stack.pop()
    assert.notEqual(inner.p,outer.p)
    view.setFloat64(outer.p+24,7,true)
    inner.resume(0)
    assert(live.has(outer.p)&&!live.has(inner.p))
    outer.resume(1)
    assert.deepEqual(values,[[Infinity,34],[7,0]])
    assert.equal(live.size,0)
}

import {coreStreamBytes,coreGetByte,coreGetLine,coreUngetByte,coreStreamPosition,coreWideStream} from '../web/crt.mjs'
{
    const data=Uint8Array.of(65,13,10,66,26,67)
    const guest=new Uint8Array(32).fill(0xcc),view=new DataView(guest.buffer)
    const fs={
        readByte(h){return h.pos<data.length?data[h.pos++]:-1},
        readInto(h,n,dest,out){
            const bytes=data.subarray(h.pos,h.pos+n)
            dest.set(bytes,out)
            h.pos+=bytes.length
            return bytes.length
        }
    }
    const h={stream:true,f:{size:data.length},pos:0,text:true}
    const errors=[],fail=n=>errors.push(n)
    const position=(api,arg,origin)=>coreStreamPosition(api,fs,h,guest,view,arg,origin,fail)
    const read=()=>coreGetByte(fs,h,fail)
    assert.equal(read(),65)
    assert.equal(read(),10)
    assert.equal(coreUngetByte(fs,h,10,fail),10)
    assert.equal(position('ftell'),1)
    assert.equal(coreStreamBytes(fs,h,4,guest,5),2)
    assert.deepEqual([...guest.slice(4,8)],[0xcc,10,66,0xcc])
    assert.equal(h.pos,4)
    assert.equal(read(),-1)
    assert(h.eof)
    assert.equal(coreUngetByte(fs,h,0,fail),0)
    assert(!h.eof)
    assert.equal(position('fseek',-20,1),-1)
    assert.equal(read(),0)
    assert.equal(read(),-1)
    h.text=false
    assert.equal(position('rewind'),0)
    assert.equal(read(),65)
    assert.equal(coreUngetByte(fs,h,255,fail),255)
    assert.equal(coreStreamBytes(fs,h,0,guest,1),0)
    assert.equal(coreStreamBytes(fs,h,12,guest,1),6)
    assert.deepEqual([...guest.slice(1,7)],[255,13,10,66,26,67])
    assert.equal(data[0],65)
    assert.equal(position('fseek',-1,2),0)
    assert.equal(coreWideStream('fgetwc',fs,h,guest,0,fail),65535)
    assert(h.eof)
    assert.equal(position('fseek',0,0),0)
    assert.equal(coreGetLine(fs,h,guest,31,2,fail),0)
    assert.equal(h.pos,0)
    assert.equal(coreGetLine(fs,h,guest,31,1,fail),31)
    assert.equal(guest[31],0)
    assert.equal(h.pos,0)
    assert.deepEqual(errors,[22])
}

import {coreOpenStream} from '../web/crt.mjs'
{
    const file={size:4},recordings=new Set(),mappings={active:f=>f===file}
    const fs={stat:()=>file,open:()=>({f:file,pos:0}),write(h){
        assert.equal(h.pos,7)
        throw Object.assign(Error('full'),{win32Error:112})
    }}
    let code
    const error=n=>code=n
    const open=mode=>coreOpenStream(fs,'a.bin',mode,0x8000,recordings,mappings,error)
    assert.equal(open('wb'),null)
    assert.equal(code,13)
    recordings.add(file)
    assert.equal(open('rb'),null)
    assert.equal(code,13)
    recordings.delete(file)
    const h=open('a+t')
    assert(h.text&&h.append)
    assert.equal(h.pos,4)
    h.pos=1
    file.size=7
    assert.equal(coreStreamWrite(fs,h,Uint8Array.of(65),error),false)
    assert.equal(code,28)
    assert.equal(h.pos,1)
    assert(h.error)
    const reader=open('rb')
    assert(!reader.text)
    assert.equal(coreStreamWrite(fs,reader,Uint8Array.of(65),error),false)
    assert.equal(code,9)
    assert(reader.error)
}

import {coreByteOperation} from '../web/crt.mjs'
for(const Buffer of [ArrayBuffer,SharedArrayBuffer]){
    const arena=new Uint8Array(new Buffer(48),8,32)
    const op=(...args)=>coreByteOperation(arena,...args)
    arena.fill(0xcc)
    arena.set([0x80,255,1,0],4)
    assert.equal(op('strlen',4),3)
    assert.equal(op('memcpy',12,4,4),12)
    assert.equal(op('memcmp',12,4,4),0)
    assert.equal(op('memchr',4,511,1),0)
    assert.equal(op('memchr',4,511,2),5)
    assert.equal(op('memmove',5,4,4),5)
    assert.deepEqual([...arena.slice(3,10)],[204,128,128,255,1,0,204])
    assert.equal(op('memcmp',4,12,4),-127)
    assert.equal(op('memmove',4,5,4),4)
    assert.equal(op('memcmp',4,12,4),0)
    assert.equal(op('memset',4,0x101,3),4)
    assert.deepEqual([...arena.slice(3,8)],[204,1,1,1,0])
    assert.equal(op('memcmp',32,32,0),0)
}
