// Scale by exact powers of two. Leave subnormal rounding to the last
// multiplication, even when the exponent itself cannot be encoded as a double.
export function coreLdexp(x,n){
    if(!x||!Number.isFinite(x))return x
    if(n>2098)return x*Infinity
    if(n< -2098)return x<0?-0:0
    while(n>1023){x*=2**1023;n-=1023}
    while(n< -1022){x*=2**-969;n+=969}
    return x*2**n
}

export function coreFrexp(x){
    if(!x||!Number.isFinite(x))return [x,0]
    let e=0
    while(Math.abs(x)>=1){x*=0.5;e++}
    while(Math.abs(x)<0.5){x*=2;e--}
    return [x,e]
}

export function coreModf(x){
    const whole=Math.trunc(x)
    if(x===whole)return [whole,x<0||Object.is(x,-0)?-0:0]
    return [whole,x-whole]
}

// The overlay writes synchronously. Map its explicit OS errors to CRT errno
// and retain the stream error indicator until clearerr or rewind.
function writeRaw(fs,stream,bytes,error){
    if(!stream?.stream||!stream.f){error(9);return false}
    const before=stream.pos
    if(stream.append)stream.pos=stream.f.size
    try{fs.write(stream,bytes);return true}
    catch(e){
        if(!Number.isInteger(e?.win32Error)||e.win32Error<=0)throw e
        if(stream.append)stream.pos=before
        stream.error=true
        error(({5:13,6:9,8:12,112:28})[e.win32Error]??5)
        return false
    }
}

export function coreDrain(fs,h,guest,error){
    if(!h?.pending)return true
    const buf=h.bufPtr?guest.subarray(h.bufPtr,h.bufPtr+h.pending):h.buf.subarray(0,h.pending)
    h.pending=0
    return writeRaw(fs,h,buf,error)
}

export function coreSetBuffer(fs,h,guest,ptr,mode,size,error){
    if(!h?.stream){error(9);return -1}
    if(mode!==4){
        if((mode!==0&&mode!==64)||size<2||size>0x7fffffff)return -1
        size&=~1
        if(ptr&&ptr>guest.length-size){error(22);return -1}
        if(!ptr&&size>0x1000000){error(12);return -1}
    }
    if(!coreDrain(fs,h,guest,error))return -1
    h.capacity=mode===4?0:size
    h.bufPtr=h.capacity?ptr:0
    h.buf=h.capacity&&!ptr?new Uint8Array(size):null
    h.pending=0
    h.eof=false
    return 0
}

export function coreStreamWrite(fs,h,bytes,error,guest,translate=h?.text){
    if(!h?.stream||!h.f){error(9);return false}
    if(h.writeDenied||h.readOnly){h.error=true;error(h.readOnly?13:9);return false}
    if(translate&&bytes.includes(10)){
        let n=bytes.length
        for(const b of bytes)if(b===10)n++
        const out=new Uint8Array(n)
        let j=0
        for(const b of bytes){if(b===10)out[j++]=13;out[j++]=b}
        bytes=out
    }
    if(!h.capacity)return writeRaw(fs,h,bytes,error)
    const buf=h.bufPtr?guest.subarray(h.bufPtr,h.bufPtr+h.capacity):h.buf
    for(let i=0;i<bytes.length;){
        const n=Math.min(bytes.length-i,h.capacity-h.pending)
        buf.set(bytes.subarray(i,i+n),h.pending)
        h.pending+=n;i+=n
        if(h.pending===h.capacity&&!coreDrain(fs,h,guest,error))return false
    }
    return true
}

// Only explicit guest values enter the CRT environment. Keep envp and
// getenv pointers in the same storage, including the trailing null pointer.
export function coreEnvironment(values,alloc,text,put){
    const entries=Object.entries(values??{}),names=new Set()
    for(const [name,value] of entries){
        if(!/^[\x20-\x3c\x3e-\x7e]+$/.test(name)||names.has(name.toUpperCase())||
           typeof value!=='string'||/[^\x01-\x7f]/.test(value)||name.length+value.length>=65535)
            throw Error('invalid guest environment')
        names.add(name.toUpperCase())
    }
    const envp=alloc((entries.length+1)*4),addresses=new Map()
    entries.forEach(([name,value],i)=>{
        const p=text(name+'='+value)
        put(envp+i*4,p)
        addresses.set(name.toUpperCase(),p+name.length+1)
    })
    put(envp+entries.length*4,0)
    return {envp,lookup:name=>addresses.get(name.toUpperCase())??0}
}

// Fixed CRT zones express hours west of UTC. With no fixed zone use the
// browser's local calendar, including its transition on the requested date.
export function coreZoneOffset(tz){
    const m=/^[A-Za-z]{3}([+-]?)(\d{1,2})(?::([0-5]\d)(?::([0-5]\d))?)?$/.exec(tz)
    if(!m||Number(m[2])>23)return null
    return (m[1]==='-'?-1:1)*(3600*Number(m[2])+60*Number(m[3]??0)+Number(m[4]??0))
}
export function coreLocalCalendar(seconds,west){
    const fixed=west!=null,date=new Date((seconds-(west??0))*1000)
    const field=name=>date['get'+(fixed?'UTC':'')+name]()
    const year=field('FullYear'),month=field('Month'),day=field('Date')
    const yday=(Date.UTC(year,month,day)-Date.UTC(year,0,1))/86400000
    const dst=!fixed&&date.getTimezoneOffset()<Math.max(new Date(year,0,1).getTimezoneOffset(),
        new Date(year,6,1).getTimezoneOffset())
    return [field('Seconds'),field('Minutes'),field('Hours'),day,month,year-1900,field('Day'),yday,+dst]
}

// Append only after the old span and both guest pointer cells have been checked.
// On failure the caller retains the table and may retry with the original cells.
export function coreDllOnExit(guest,callback,first,last,{get,put,alloc,retire,live}){
    const cell=p=>Number.isInteger(p)&&p>0&&p<=guest.length-4
    if(!callback||!cell(first)||!cell(last)||Math.abs(first-last)<4)return 0
    const old=get(first),end=get(last),used=end-old
    const capacity=old?live.get(old):0
    if(old&&(!capacity||old+capacity>guest.length))return 0
    if(used<0||used%4||used>capacity||used>guest.length-4)return 0
    const overlaps=p=>p<old+capacity&&p+4>old
    if(overlaps(first)||overlaps(last))return 0
    const next=alloc(used+4)
    if(!next)return 0
    if(used)guest.copyWithin(next,old,end)
    put(next+used,callback)
    put(first,next)
    put(last,next+used+4)
    if(old)retire(old)
    return callback
}

// C locale pointers and lengths count guest bytes, including malformed UTF-8.
function coreStringEnd(bytes,ptr){
    const end=bytes.indexOf(0,ptr)
    if(end<0)throw Error('unterminated guest string')
    return end
}

export function coreStringCopy(bytes,dst,src,append=false,limit=Infinity){
    const at=append?coreStringEnd(bytes,dst):dst
    const stop=Math.min(bytes.length,src+limit)
    let end=bytes.subarray(src,stop).indexOf(0)
    if(end<0){
        if(stop-src!==limit)throw Error('unterminated guest string')
        end=limit
    }
    if(at+end>=bytes.length)throw Error('string destination outside guest')
    bytes.copyWithin(at,src,src+end)
    bytes[at+end]=0
    return dst
}

export function coreStringSearch(bytes,src,pattern){
    const size=coreStringEnd(bytes,pattern)-pattern
    if(!size)return src
    const last=coreStringEnd(bytes,src)-size
    for(let at=src;at<=last;at++){
        let i=0
        while(i<size&&bytes[at+i]===bytes[pattern+i])i++
        if(i===size)return at
    }
    return 0
}

export function coreStringSpan(bytes,src,set,accept){
    const members=bytes.subarray(set,coreStringEnd(bytes,set))
    for(let at=src;at<bytes.length;at++){
        if(!bytes[at]||members.includes(bytes[at])!==accept)return at-src
    }
    throw Error('unterminated guest string')
}

export function coreWideLength(view,src){
    let end=src
    while(view.getUint16(end,true))end+=2
    return (end-src)/2
}

// C locale, one byte per character. A null output requests the full length.
export function coreLocaleConvert(view,dst,src,count,narrow,errno){
    for(let i=0;!dst||i<count;i++){
        const unit=narrow?view.getUint16(src+2*i,true):view.getUint8(src+i)
        if(unit>255){errno(42);return -1}
        if(dst){
            if(narrow)view.setUint8(dst+i,unit)
            else view.setUint16(dst+2*i,unit,true)
        }
        if(!unit)return i
    }
    return count
}

export function coreStringCase(bytes,src,upper){
    const end=coreStringEnd(bytes,src),first=upper?97:65
    for(let i=src;i<end;i++){
        const ch=bytes[i]
        if(ch>=first&&ch<first+26)bytes[i]=ch^32
    }
    return src
}

export function coreStringDup(bytes,src,alloc,errno){
    if(!src)return 0
    const end=coreStringEnd(bytes,src)+1
    let result
    try{result=alloc(end-src)}
    catch(e){if(!e?.message?.startsWith('heap exhausted'))throw e}
    if(!result){errno(12);return 0}
    bytes.copyWithin(result,src,end)
    return result
}

function coreDigitValue(ch){
    if(ch>=48&&ch<=57)return ch-48
    if(ch>=65&&ch<=90)return ch-55
    if(ch>=97&&ch<=122)return ch-87
    return 36
}

// x86 long is 32 bits. Return the exact two's-complement bit pattern so
// the dispatcher can split a 64-bit result into EDX:EAX without rounding.
export function coreParseInteger(bytes,src,base,signed,bits,errno){
    if(base!==0&&(base<2||base>36)){
        errno(22)
        return {value:0n,end:src}
    }
    let at=src
    while(bytes[at]===32||(bytes[at]>=9&&bytes[at]<=13))at++
    const negative=bytes[at]===45
    if(negative||bytes[at]===43)at++
    if((!base||base===16)&&bytes[at]===48&&(bytes[at+1]|32)===120&&coreDigitValue(bytes[at+2])<16){
        base=16
        at+=2
    }
    if(!base)base=bytes[at]===48?8:10
    const first=at,radix=BigInt(base)
    const top=1n<<BigInt(signed?bits-1:bits)
    const limit=signed&&negative?top:top-1n
    let value=0n
    while(at<bytes.length){
        const digit=coreDigitValue(bytes[at])
        if(digit>=base)break
        if(value<=limit)value=value*radix+BigInt(digit)
        at++
    }
    if(at>=bytes.length)throw Error('unterminated integer')
    if(at===first)return {value:0n,end:src}
    if(value>limit){
        errno(34)
        value=signed&&negative?-limit:limit
    }else if(negative)value=-value
    return {value:BigInt.asUintN(bits,value),end:at}
}

// Match the guest CRT's unary domain and range errors. The caller owns ST(0).
// i386 _exception: type, name, arg1, arg2 and retval. Allocate a record
// per callback so a nested guest math call cannot clobber the outer result.
export function coreMathCallback(view,alloc,release,callback,handler,name,x,y,result,code,done){
    const p=alloc(32+name.length+1)
    const singular=(name==='log'||name==='log10'||name==='pow')&&x===0
    view.setInt32(p,code===33?1:singular?2:3,true)
    view.setUint32(p+4,p+32,true)
    for(let i=0;i<=name.length;i++)view.setUint8(p+32+i,name.charCodeAt(i)||0)
    for(const [i,v] of [x,y,result].entries())view.setFloat64(p+8+i*8,v,true)
    callback(handler,[p],handled=>{
        const value=view.getFloat64(p+24,true)
        release(p)
        done(value,handled?0:code)
    },true)
}

export function coreUnaryMath(name,x,errno){
    const result=Math[name==='fabs'?'abs':name](x)
    if(Number.isNaN(result)&&!Number.isNaN(x))errno(33)
    else if(!Number.isFinite(result)&&Number.isFinite(x))errno(34)
    return result
}

// Legacy i386 _timeb has a 32-bit time_t and two bytes of trailing padding.
// The timezone field is standard time in minutes west, independent of DST.
export function coreCrtClock(view,name,out,ms,west,errno){
    const binary=name==='_ftime'
    if(!binary&&name!=='_strdate'&&name!=='_strtime')throw Error('unexpected clock API')
    if(!out||out>view.byteLength-(binary?12:9)){errno(22);return 0}
    const seconds=Math.floor(ms/1000)
    const [sec,min,hour,day,month,year,,,dst]=coreLocalCalendar(seconds,west)
    if(binary){
        if(seconds<0||seconds>0x7fffffff){errno(34);return 0}
        const minutes=west==null?Math.max(new Date(year+1900,0,1).getTimezoneOffset(),
            new Date(year+1900,6,1).getTimezoneOffset()):Math.trunc(west/60)
        view.setInt32(out,seconds,true)
        view.setUint16(out+4,ms-seconds*1000,true)
        view.setInt16(out+6,minutes,true)
        view.setInt16(out+8,dst,true)
        return 0
    }
    const date=name==='_strdate'
    const text=(date?[month+1,day,year%100]:[hour,min,sec]).map(x=>String(x).padStart(2,'0')).join(date?'/':':')
    for(let i=0;i<8;i++)view.setUint8(out+i,text.charCodeAt(i))
    view.setUint8(out+8,0)
    return out
}

// i386 time_t and struct tm. Normalize the caller's fields only on success.
export function coreMakeTime(fields,west){
    const [sec,min,hour,day,month,year]=fields
    if(year<69||year>139)return null
    const ms=west==null?new Date(year+1900,month,day,hour,min,sec).getTime():
        Date.UTC(year+1900,month,day,hour,min,sec)+west*1000
    const seconds=ms/1000
    if(!Number.isInteger(seconds)||seconds<0||seconds>0x7fffffff)return null
    return {seconds,calendar:coreLocalCalendar(seconds,west)}
}

export function coreAsciiTime([sec,min,hour,day,month,year,weekday]){
    if(sec<0||sec>60||min<0||min>59||hour<0||hour>23||day<1||day>31||
        month<0||month>11||weekday<0||weekday>6||year<0||year>8099)return null
    const week='Sun Mon Tue Wed Thu Fri Sat'.split(' ')
    const months='Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')
    const clock=[hour,min,sec].map(n=>String(n).padStart(2,'0')).join(':')
    return [week[weekday],months[month],String(day).padStart(2,' '),clock,1900+year].join(' ')+'\n'
}

// Reject offsets which the JS file backend cannot represent exactly.
export function coreCrtPosition(stream,delta,origin,narrow,errno){
    const fail=code=>{errno(code);return -1}
    if(!stream?.f)return fail(9)
    if(origin!==0&&origin!==1&&origin!==2)return fail(22)
    const base=origin===0?0:origin===1?stream.pos:stream.f.size
    const pos=BigInt(base)+delta
    if(pos<0n||pos>(narrow?0x7fffffffn:BigInt(Number.MAX_SAFE_INTEGER)))return fail(22)
    delete stream.pushback
    stream.pos=Number(pos)
    stream.eof=false
    return stream.pos
}

// The guest C locale classifies ASCII only. Keep the native classification bits.
export function coreByteClass(api,c){
    if(c<0||c>127)return 0
    if(api==='iscntrl')return c<32||c===127?32:0
    if(c===32)return api==='isprint'?64:0
    if(c<33||c>126)return 0
    const mask=c>=65&&c<=90?1:c>=97&&c<=122?2:c>=48&&c<=57?4:16
    return api==='ispunct'?mask&16:mask
}

export function coreDecimal64(guest,src,wide,errno){
    const step=wide?2:1
    const invalid=()=>{errno(22);return 0n}
    if(!src)return invalid()
    const next=()=>{
        if(src>guest.length-step)return -1
        const value=guest[src]|(wide?guest[src+1]<<8:0)
        src+=step
        return value
    }
    let c=next()
    while(c===32||c>=9&&c<=13)c=next()
    const negative=c===45
    if(negative||c===43)c=next()
    const limit=negative?1n<<63n:(1n<<63n)-1n
    let value=0n
    while(c>=48&&c<=57){
        if(value<=limit)value=value*10n+BigInt(c-48)
        c=next()
    }
    if(c<0)return invalid()
    if(value>limit){errno(34);value=limit}
    return BigInt.asUintN(64,negative?-value:value)
}

// VC7 English C locale. Preserve arbitrary literal bytes in ANSI formats.
const crtWeek='Sunday Monday Tuesday Wednesday Thursday Friday Saturday'.split(' ')
const crtMonths='January February March April May June July August September October November December'.split(' ')
// Opaque English C locale snapshot shared by _Gettnames and _Strftime.
// Keep the narrow calendar strings and pointer table in one freeable block.
const timeNames=[...crtWeek.map(s=>s.slice(0,3)),...crtWeek,...crtMonths.map(s=>s.slice(0,3)),
    ...crtMonths,'AM','PM','MM/dd/yy','dddd, MMMM dd, yyyy','HH:mm:ss']
const timeBytes=184+timeNames.reduce((n,s)=>n+s.length+1,0)
export function coreTimeNames(view,alloc){
    const base=alloc(timeBytes)
    if(!base)return 0
    let p=base+184
    for(const [i,s] of timeNames.entries()){
        view.setUint32(base+i*4,p,true)
        for(let j=0;j<s.length;j++)view.setUint8(p++,s.charCodeAt(j))
        view.setUint8(p++,0)
    }
    view.setUint32(base+172,0x409,true)
    view.setUint32(base+176,1,true)
    view.setUint32(base+180,0,true)
    return base
}
export function coreIsTimeNames(view,base,size){
    if(!(size>=timeBytes)||base<=0||base>view.byteLength-timeBytes)return false
    let p=base+184
    for(const [i,s] of timeNames.entries()){
        if(view.getUint32(base+i*4,true)!==p)return false
        for(let j=0;j<s.length;j++)if(view.getUint8(p++)!==s.charCodeAt(j))return false
        if(view.getUint8(p++))return false
    }
    return view.getUint32(base+172,true)===0x409&&view.getUint32(base+176,true)===1
}
export function coreCalendarNames(months){
    return (months?crtMonths:crtWeek).map(s=>':'+s.slice(0,3)+':'+s).join('')
}
export function coreStrftime(guest,out,capacity,format,fields,errno){
    const invalid=()=>{errno(22);return 0}
    if(!out||!capacity||out>guest.length-capacity||!format||format>=guest.length)return invalid()
    const [sec,min,hour,day,month,year,weekday,yday]=fields
    if(!coreAsciiTime(fields)||yday<0||yday>365)return invalid()
    const full=year+1900
    let used=0
    for(let i=format;i<guest.length;i++){
        let part=String.fromCharCode(guest[i])
        if(!guest[i]){guest[out+used]=0;return used}
        if(part==='%'){
            const short=guest[++i]===35
            if(short)i++
            const num=(n,width=2)=>String(n).padStart(short?1:width,'0')
            const date=()=>short?crtWeek[weekday]+', '+crtMonths[month]+' '+day+', '+full:
                num(month+1)+'/'+num(day)+'/'+num(full%100)
            const clock=()=>[hour,min,sec].map(n=>String(n).padStart(2,'0')).join(':')
            switch(String.fromCharCode(guest[i])){
            case '%':part='%';break
            case 'a':part=crtWeek[weekday].slice(0,3);break
            case 'A':part=crtWeek[weekday];break
            case 'b':part=crtMonths[month].slice(0,3);break
            case 'B':part=crtMonths[month];break
            case 'c':part=date()+' '+clock();break
            case 'x':part=date();break
            case 'X':part=clock();break
            case 'd':part=num(day);break
            case 'H':part=num(hour);break
            case 'I':part=num(hour%12||12);break
            case 'j':part=num(yday+1,3);break
            case 'm':part=num(month+1);break
            case 'M':part=num(min);break
            case 'p':part=hour<12?'AM':'PM';break
            case 'S':part=num(sec);break
            case 'U':part=num(Math.floor((yday+7-weekday)/7));break
            case 'W':part=num(Math.floor((yday+7-(weekday+6)%7)/7));break
            case 'w':part=String(weekday);break
            case 'y':part=num(full%100);break
            case 'Y':part=String(full);break
            default:guest[out]=0;return invalid()
            }
        }
        if(used+part.length>=capacity){guest[out]=0;return 0}
        for(let j=0;j<part.length;j++)guest[out+used++]=part.charCodeAt(j)
    }
    guest[out]=0
    return invalid()
}

export function coreCrtErrorText(code){
    return ({0:'No error',1:'Operation not permitted',2:'No such file or directory',3:'No such process',
        4:'Interrupted function call',5:'Input/output error',6:'No such device or address',
        7:'Arg list too long',8:'Exec format error',9:'Bad file descriptor',10:'No child processes',
        11:'Resource temporarily unavailable',12:'Not enough space',13:'Permission denied',14:'Bad address',
        16:'Resource device',17:'File exists',18:'Improper link',19:'No such device',20:'Not a directory',
        21:'Is a directory',22:'Invalid argument',23:'Too many open files in system',24:'Too many open files',
        25:'Inappropriate I/O control operation',27:'File too large',28:'No space left on device',
        29:'Invalid seek',30:'Read-only file system',31:'Too many links',32:'Broken pipe',
        33:'Domain error',34:'Result too large',36:'Resource deadlock avoided',38:'Filename too long',
        39:'No locks available',40:'Function not implemented',41:'Directory not empty',
        42:'Illegal byte sequence'}[code]??'Unknown error')
}

// VC71 data exports are addresses of guest objects, never import trampolines.
// Keep the two zone buffers stable when the guest refreshes TZ.
export function coreCrtGlobals(guest,base,put){
    if(!Number.isInteger(base)||base<=0||base%4||base>guest.length-2048)
        throw Error('invalid CRT data area')
    const count=43,names=base+32,list=names+128
    const slots={_timezone:base,_daylight:base+4,_tzname:base+8,_sys_nerr:base+16,_sys_errlist:list,_HUGE:base+24}
    put(slots._HUGE,0)
    put(slots._HUGE+4,0x7ff00000)
    put(slots._sys_nerr,count)
    const encoder=new TextEncoder()
    let next=list+4*(count+1)
    for(let i=0;i<=count;i++){
        const bytes=encoder.encode(coreCrtErrorText(i)+'\0')
        if(next+bytes.length>base+2048)throw Error('CRT error table overflow')
        put(list+4*i,next)
        guest.set(bytes,next)
        next+=bytes.length
    }
    function update(tz,year=new Date().getFullYear()){
        const fixed=coreZoneOffset(tz)
        let standard=tz.slice(0,3),summer='',offset=fixed
        if(fixed==null){
            // Same January/July approximation used by coreLocalCalendar.
            const dates=[new Date(year,0,1),new Date(year,6,1)]
            dates.sort((a,b)=>b.getTimezoneOffset()-a.getTimezoneOffset())
            offset=dates[0].getTimezoneOffset()*60
            const format=new Intl.DateTimeFormat('en-US',{timeZoneName:'short'})
            const name=date=>format.formatToParts(date).find(p=>p.type==='timeZoneName').value
            standard=name(dates[0])
            if(dates[1].getTimezoneOffset()*60!==offset)summer=name(dates[1])
        }
        put(slots._timezone,offset)
        put(slots._daylight,+!!summer)
        for(const [i,label] of [standard,summer].entries()){
            const ptr=names+64*i
            guest.fill(0,ptr,ptr+64)
            guest.set(encoder.encode(label).subarray(0,63),ptr)
            put(slots._tzname+i*4,ptr)
        }
        return fixed
    }
    return {slots,update}
}

// Guest-only CRT worker and numbered lock state. Wait predicates run before
// the scheduler restores the waiter's TEB, so use the supplied guest ID.
export function coreCrtThreads(threads,handles,next,put,valid,error){
    function begin(extended,entry,size,arg,flags,out,security){
        const fail=code=>{error(code);return extended?0:0xffffffff}
        if(!valid(entry,1)||security||flags&~0x10004||out&&!valid(out,4))return fail(22)
        const task=threads.create(entry,arg,size,!!(flags&4))
        if(!task)return fail(11)
        const handle=next()
        if(!extended)task.crtAutoClose=true
        handles.set(handle,task)
        if(out)put(out,task.id)
        return handle
    }
    function lock(number){
        const key='crt.lock.'+number
        function acquire(id){
            const state=handles.get(key)
            if(!state)handles.set(key,{owner:id,depth:1})
            else if(state.owner===id)state.depth++
            else return
            return 0
        }
        if(acquire(threads.id)===undefined)threads.block(acquire)
    }
    function unlock(number){
        const key='crt.lock.'+number,state=handles.get(key)
        if(state?.owner!==threads.id){error(1);return}
        if(!--state.depth)handles.delete(key)
    }
    function exit(id){
        for(const [key,state] of handles){
            if(typeof key==='string'&&key.startsWith('crt.lock.')&&state.owner===id)
                handles.delete(key)
            if(state?.kind==='thread'&&state.id===id&&state.crtAutoClose)handles.delete(key)
        }
    }
    return {begin,lock,unlock,exit}
}

// Pop before invoking the guest so callbacks registered during teardown
// run before older entries. Never keep a JS frame across a guest return.
export function coreCrtExit(callbacks,invoke,handles,flush,done){
    function advance(){
        while(callbacks.length){
            const pc=callbacks.pop()
            if(pc)return invoke(pc,[],advance,true)
        }
        for(const h of handles.values())if(h?.stream)flush(h)
        done()
    }
    advance()
}

// VC71 x86 exception: vptr, ANSI message, ownership flag. The guest sees
// callable slots rather than host pointers. No RTTI or native unwinder.
export function coreCrtExceptions(guest,base,get,put,alloc,release,whatPC,deletePC){
    const fallback=base+32,handler=base+64
    function valid(p,n){
        if(!p||p>guest.length-n)throw Error('invalid CRT object')
        return p
    }
    function initialize(){
        valid(base,68)
        guest.fill(0,base,base+68)
        for(let i=0;i<3;i++){
            put(base+8*i,deletePC+16*i)
            if(i!==2)put(base+8*i+4,whatPC)
        }
        guest.set(new TextEncoder().encode('Unknown exception\0'),fallback)
    }
    function construct(self,kind,message,owned){
        valid(self,12)
        if(owned && message){
            const end=guest.indexOf(0,valid(message,1))
            if(end<0)throw Error('unterminated CRT message')
            const dest=alloc(end-message+1)
            if(dest)guest.copyWithin(dest,message,end+1)
            message=dest
        }
        put(self,base+8*kind)
        put(self+4,message)
        put(self+8,owned)
        return self
    }
    function copy(self,kind,src){
        valid(src,12)
        return construct(self,kind,get(src+4),get(src+8))
    }
    function destroy(self,kind){
        valid(self,kind===2?8:12)
        const p=get(self+4)
        if(p && (kind===2||get(self+8)))release(p)
        put(self,kind===2?base+16:base)
    }
    function deleting(self,kind,flags){
        if(flags&2){
            if(kind===2)throw Error('unsupported type_info array')
            const start=valid(self-4,4),length=get(start)
            valid(self,12*length)
            for(let i=length;i>0;i--)destroy(self+12*(i-1),kind)
            if(flags&1)release(start)
            return start
        }
        destroy(self,kind)
        if(flags&1)release(self)
        return self
    }
    return {initialize,construct,copy,destroy,deleting,
        indirect(self,ref){return construct(self,0,get(valid(ref,4)),1)},
        what(self){return get(valid(self,12)+4)||fallback},
        exchange(fn){const previous=get(handler);put(handler,fn);return previous},
        current(){return get(handler)}}
}

// A lookahead never commits the first byte after the field. The file adapter
// also restores the physical cursor after a speculative CRLF read.
export function coreScan(guest,view,fmt,arg,read,tell,seek,error){
    let assigned=0,next=2,used=0,look,after
    function peek(){
        if(look===undefined){
            const pos=tell()
            look=read()
            after=tell()
            seek(pos)
        }
        return look
    }
    function take(){
        const ch=peek()
        if(ch>=0){seek(after);used++;look=undefined}
        return ch
    }
    function space(ch){return ch===32||ch>=9&&ch<=13}
    function skipSpace(){while(space(peek()))take()}
    function output(size){
        const ptr=arg(next++)
        if(!ptr||ptr>guest.length-size){error(22);return 0}
        return ptr
    }
    for(let i=0;i<fmt.length;){
        if(space(fmt.charCodeAt(i))){skipSpace();i++;continue}
        if(fmt[i]!=='%'||fmt[i+1]==='%'){
            if(fmt[i]==='%')i++
            if(peek()<0)return assigned||-1
            if(peek()!==fmt.charCodeAt(i++))break
            take();continue
        }
        const spec=/^%(\*?)(\d*)(I64|ll|[hl]?)([sdiuoxXpcnfeEgG\[])/.exec(fmt.slice(i))
        if(!spec)throw Error('unsupported scanf '+fmt)
        const [,skip,num,len,raw]=spec,type=raw.toLowerCase()
        i+=spec[0].length
        const width=Number(num)||(type==='c'?1:Infinity),start=used
        let set,negate=false
        if(type==='['){
            set=new Set()
            if(fmt[i]==='^'){negate=true;i++}
            if(fmt[i]===']')set.add(fmt.charCodeAt(i++))
            while(i<fmt.length&&fmt[i]!==']'){
                const lo=fmt.charCodeAt(i++)
                if(fmt[i]==='-'&&i+1<fmt.length&&fmt[i+1]!==']'){
                    const hi=fmt.charCodeAt(i+1)
                    for(let j=Math.min(lo,hi);j<=Math.max(lo,hi);j++)set.add(j)
                    i+=2
                }else set.add(lo)
            }
            if(fmt[i++]!==']')throw Error('unterminated scanf scanset')
        }
        if(!'c[n'.includes(type))skipSpace()
        if(type!=='n'&&peek()<0)return assigned||-1
        if('sc['.includes(type)){
            if(len==='l')throw Error('unsupported wide scanf field')
            const bytes=[]
            let n=0
            while(n<width&&peek()>=0){
                if(type==='s'&&space(peek())||set&&set.has(peek())===negate)break
                if(!skip)bytes.push(peek())
                take();n++
            }
            if(!n)break
            if(!skip){
                if(type!=='c')bytes.push(0)
                const ptr=output(bytes.length)
                if(!ptr)return assigned||-1
                guest.set(bytes,ptr);assigned++
            }
            continue
        }
        const float='feg'.includes(type),begin=used
        const ch=()=>used-begin<width&&peek()>=0?String.fromCharCode(peek()):''
        let value=start
        if(type!=='n'){
            const sign=ch()==='-'?-1:1
            if(ch()==='+'||ch()==='-')take()
            if(float){
                let digits=''
                while(/\d/.test(ch()))digits+=String.fromCharCode(take())
                if(ch()==='.'){
                    take();digits+='.'
                    while(/\d/.test(ch()))digits+=String.fromCharCode(take())
                }
                if(!/\d/.test(digits))break
                if(/[eE]/.test(ch())){
                    take();digits+='e'
                    if(/[+-]/.test(ch()))digits+=String.fromCharCode(take())
                    if(!/\d/.test(ch()))break
                    while(/\d/.test(ch()))digits+=String.fromCharCode(take())
                }
                value=sign*Number(digits)
            }else{
                let base='xp'.includes(type)?16:type==='o'?8:10,n=0,v=0n
                if('ixp'.includes(type)&&ch()==='0'){
                    take();n++
                    if(/[xX]/.test(ch())){take();base=16;n=0}
                    else if(type==='i')base=8
                }
                for(;;){
                    const digit=parseInt(ch(),base)
                    if(!Number.isFinite(digit))break
                    v=BigInt.asUintN(64,v*BigInt(base)+BigInt(digit))
                    take();n++
                }
                if(!n)break
                value=sign<0?-v:v
            }
        }
        if(skip)continue
        const size=float?(len==='l'?8:4):len==='h'?2:len==='ll'||len==='I64'?8:4
        const dest=output(size)
        if(!dest)return assigned||-1
        if(float)view[size===8?'setFloat64':'setFloat32'](dest,value,true)
        else if(size===8)view.setBigUint64(dest,BigInt(value),true)
        else view[size===2?'setUint16':'setUint32'](dest,Number(BigInt.asUintN(32,BigInt(value))),true)
        if(type!=='n')assigned++
    }
    return assigned
}

export function coreReadByte(fs,h){
    if(h.pushback){
        const {byte,resume}=h.pushback
        delete h.pushback
        h.pos=resume
        return byte
    }
    const byte=fs.readByte(h)
    if(!h.text)return byte
    if(byte===26){h.pos--;return -1}
    if(byte!==13)return byte
    const next=fs.readByte(h)
    if(next===10)return 10
    if(next>=0)h.pos--
    return 13
}

export function coreStreamMode(h,mode,error){
    if(!h?.stream){error(9);return -1}
    if(mode!==0x4000&&mode!==0x8000){error(22);return -1}
    const old=h.text?0x4000:0x8000
    h.text=mode===0x4000
    return old
}

// _tempnam returns an allocated candidate, without creating a guest file.
export function coreTempName(state,tmp,dir,prefix,exists,occupied,error){
    const fail=code=>{error(code);return null}
    if(/[\\/:*?"<>|]/.test(prefix))return fail(22)
    const base=[tmp,dir,'\\',state.cwd].find(p=>p&&exists(p))
    if(!base)return fail(2)
    const stem=base.replace(/[\\/]+$/,'')+'\\'+prefix
    if(stem.length+6>=260)return fail(34)
    for(let i=0;i<1000000;i++){
        const id=state.temp=((state.temp||0)+1)%1000000
        const name=stem+String(id).padStart(6,'0')
        if(!occupied(name))return name
    }
    return fail(17)
}

// One byte of pushback belongs to the stream, never to its backing file.
// Remember the physical resume position across text-mode CRLF translation.
export function coreUngetByte(fs,h,value,error){
    if(!h?.stream){error(9);return -1}
    if(!h.pos||h.pushback||(value|0)===-1)return -1
    const resume=h.pos,byte=value&255
    let pos=resume-1
    if(h.text&&pos&&byte===10){
        h.pos=pos-1
        if(fs.readByte(h)===13&&fs.readByte(h)===10)pos--
    }
    h.pushback={byte,resume}
    h.pos=pos
    h.eof=false
    return byte
}

export function coreStreamBytes(fs,h,n,bytes,out){
    let i=0
    if(n&&h.pushback)bytes[out+i++]=coreReadByte(fs,h)
    if(!h.text)return i===n?i:i+fs.readInto(h,n-i,bytes,out+i)
    while(i<n){
        const byte=coreReadByte(fs,h)
        if(byte<0)break
        bytes[out+i++]=byte
    }
    return i
}

export function coreGetByte(fs,h,error){
    if(!h?.stream){error(9);return -1}
    const byte=coreReadByte(fs,h)
    if(byte<0)h.eof=true
    return byte
}

export function coreGetLine(fs,h,guest,out,count,error){
    if(!h?.stream){error(9);return 0}
    if((count|0)<=0||!out||out>guest.length-count){error(22);return 0}
    let i=0
    while(i<count-1){
        const byte=coreGetByte(fs,h,error)
        if(byte<0)break
        guest[out+i++]=byte
        if(byte===10)break
    }
    if(!i&&count!==1)return 0
    guest[out+i]=0
    return out
}

export function coreWideStream(api,fs,h,guest,value,error){
    if(!h?.stream){error(9);return 0xffff}
    const unit=value&65535
    if(api==='fputwc')
        return coreStreamWrite(fs,h,Uint8Array.of(unit,unit>>8),error,guest,false)?unit:0xffff
    if(api==='ungetwc'){
        if(h.pos<2||unit===0xffff||h.pushback)return 0xffff
        const before=h.pos
        h.pos-=2
        const lo=fs.readByte(h),hi=fs.readByte(h)
        if(lo>=0&&hi>=0&&(lo|(hi<<8))===unit){h.pos=before-2;h.eof=false;return unit}
        h.pos=before
        return 0xffff
    }
    const lo=h.pushback?coreReadByte(fs,h):fs.readByte(h)
    if(lo<0){h.eof=true;return 0xffff}
    const hi=fs.readByte(h)
    if(hi<0){h.eof=true;return 0xffff}
    return lo|(hi<<8)
}

export function coreStreamPosition(api,fs,h,guest,view,arg,origin,error){
    if(!h?.stream){error(9);return -1}
    if(api==='ftell'){
        const position=(h.append&&h.pending?h.f.size:h.pos)+(h.pending||0)
        if(position>0x7fffffff){error(22);return -1}
        return position
    }
    if(api==='fgetpos'||api==='fsetpos'){
        if(!arg||arg>guest.length-8){error(22);return -1}
    }
    if(!coreDrain(fs,h,guest,error))return -1
    switch(api){
    case 'rewind':
        h.pos=0;h.eof=h.error=false
        delete h.pushback
        return 0
    case 'fgetpos':
        view.setBigInt64(arg,BigInt(h.pos),true)
        return 0
    case 'fsetpos':
        return coreCrtPosition(h,view.getBigInt64(arg,true),0,false,error)<0?-1:0
    case 'fseek':
        // Preserve the guest CRT's errno on a negative resulting offset.
        if(origin>2){error(22);return -1}
        return coreCrtPosition(h,BigInt(arg|0),origin,true,()=>{})<0?-1:0
    default:throw Error(api)
    }
}

// Keep the file object shared across handles. Append resolves EOF again
// inside writeRaw because another stream may grow the file before flush.
export function coreOpenStream(fs,path,mode,fmode,recordings,mappings,error,canOpen){
    const fail=code=>{error(code);return null}
    if(!/^[raw]/.test(mode)||!path)return fail(22)
    const file=fs.stat(path),append=mode[0]==='a',truncate=mode[0]==='w'
    const writeDenied=mode[0]==='r'&&!mode.includes('+')
    if((file?.readOnly&&!writeDenied)||recordings.has(file)||truncate&&mappings.active(file))return fail(13)
    const access=mode.includes('+')?0xc0000000:writeDenied?0x80000000:0x40000000
    if(canOpen&&!canOpen(file,access,3))return fail(13)
    const h=fs.open(path,truncate?2:append?4:3)
    if(!h)return fail(2)
    if(append)h.pos=h.f.size
    h.stream=true
    h.access=access
    h.share=3
    h.append=append
    h.writeDenied=writeDenied
    h.text=!mode.includes('b')&&(mode.includes('t')||fmode!==0x8000)
    return h
}

// VC byte operations on the guest arena. Wasm fast imports keep their own
// implementations, so exercise this dispatch independently of the fast path.
export function coreByteOperation(guest,api,a,b,count){
    switch(api){
    case 'strlen':return guest.indexOf(0,a)-a
    case 'memcpy':case 'memmove':
        guest.copyWithin(a,b,b+count)
        return a
    case 'memset':
        guest.fill(b,a,a+count)
        return a
    case 'memcmp':
        for(let i=0;i<count;i++){
            const diff=guest[a+i]-guest[b+i]
            if(diff)return diff
        }
        return 0
    case 'memchr':{
        const i=guest.subarray(a,a+count).indexOf(b&255)
        return i<0?0:a+i
    }
    default:throw Error('unexpected guest byte operation '+api)
    }
}
