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
export function coreStreamWrite(fs,stream,bytes,error){
    if(!stream?.stream||!stream.f){error(9);return false}
    try{fs.write(stream,bytes);return true}
    catch(e){
        if(!Number.isInteger(e?.win32Error)||e.win32Error<=0)throw e
        stream.error=true
        error(({5:13,6:9,8:12,112:28})[e.win32Error]??5)
        return false
    }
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
