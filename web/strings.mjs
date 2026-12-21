// The guest CRT uses the C locale. Compare bytes without decoding UTF-8 or
// scanning past the count supplied to strncmp and _strnicmp.
export function compareBytes(bytes,a,b,limit,fold){
    for(let i=0;i<limit;i++){
        let x=bytes[a+i],y=bytes[b+i]
        if(x===undefined||y===undefined)throw Error('string outside guest')
        if(fold){
            if(x>=65&&x<=90)x+=32
            if(y>=65&&y<=90)y+=32
        }
        if(x!==y)return x<y?-1:1
        if(!x)return 0
    }
    return 0
}

// MSVCRT strtok stores a separate continuation for each guest thread.
export function tokenizer(bytes){
    const cursors=new Map()
    function strtok(thread,ptr,separators){
        let pos=ptr||cursors.get(thread)
        if(!pos)return 0
        const end=bytes.indexOf(0,separators)
        if(end<0)throw Error('unterminated delimiters')
        const split=bytes.subarray(separators,end)
        while(bytes[pos]&&split.includes(bytes[pos]))pos++
        const start=pos
        while(bytes[pos]&&!split.includes(bytes[pos]))pos++
        if(pos>=bytes.length)throw Error('unterminated token')
        if(bytes[pos]){
            bytes[pos]=0
            cursors.set(thread,pos+1)
        }else cursors.delete(thread)
        return start===pos?0:start
    }
    strtok.exit=thread=>cursors.delete(thread)
    return strtok
}

// CT_CTYPE1 returns a mask per UTF-16 code unit. The offline English UI
// uses this path for HUD messages formatted by the guest C++ runtime.
export function ctype1(ch){
    const s=String.fromCharCode(ch)
    return (/\p{Lu}/u.test(s)?1:0)|(/\p{Ll}/u.test(s)?2:0)|
        (/\p{Nd}/u.test(s)?4:0)|(/\p{White_Space}/u.test(s)?8:0)|
        (/[\p{P}\p{S}]/u.test(s)?16:0)|(/\p{Cc}/u.test(s)?32:0)|
        (/[\t\p{Zs}]/u.test(s)?64:0)|(/[0-9a-fA-F]/.test(s)?128:0)|
        (/\p{L}/u.test(s)?256:0)|(/\p{Assigned}/u.test(s)?512:0)
}

// Cache parsed formats by content. Guest buffers can be rewritten at the
// same address, and argument values and dynamic precisions change per call.
export function formatter(guest,view,get,str){
    const cache=new Map(),encoder=new TextEncoder()
    function parse(format){
        const parts=[]
        let offset=0
        for(const m of format.matchAll(/%([0-9]*)(?:[.]([0-9]+|[*]))?(I64|l)?(.)/g)){
            const [token,width,prec,length,t]=m
            parts.push({literal:format.slice(offset,m.index),width:+width,
                pad:width[0]==='0'?'0':' ',prec,length,t})
            offset=m.index+token.length
        }
        const plan={parts,tail:format.slice(offset)}
        if(format.length<=512){
            if(cache.size===256)cache.clear()
            cache.set(format,plan)
        }
        return plan
    }
    function string(ptr,wide){
        if(!ptr)return '(null)'
        if(!wide)return str(ptr)
        let out=''
        for(let i=0;i<65536;i++){
            const ch=view.getUint16(ptr+2*i,true)
            if(!ch)return out
            out+=String.fromCharCode(ch)
        }
        throw Error('unterminated wide string')
    }
    return function formatGuest(s,sp,a,b,c){
        const wide=s==='_vsnwprintf'||s==='swprintf',bounded=s.startsWith('_')
        const stream=s==='printf'||s==='fprintf'||s==='vfprintf'
        const limit=bounded?b:0x100000
        const format=string(bounded?c:s==='printf'?a:b,wide)
        let pos=sp+(bounded?16:s==='printf'?8:12)
        if(s.includes('v'))pos=get(pos)
        const {parts,tail}=cache.get(format)??parse(format)
        let result=''
        for(const {literal,width,pad,prec,length,t} of parts){
            result+=literal
            let precision=prec
            if(precision==='*'){precision=get(pos);pos+=4}
            if('gfe'.includes(t)){
                const f=view.getFloat64(pos,true);pos+=8
                const digits=Math.min(100,+(precision??6))
                result+=t==='g'?String(+f.toPrecision(Math.max(1,digits))):
                    t==='e'?f.toExponential(digits):f.toFixed(digits)
                continue
            }
            if(t==='%'){result+='%';continue}
            if(length==='I64'){
                if(!'diuoxX'.includes(t))throw Error('format '+format)
                const signed=t==='d'||t==='i'
                const n=signed?view.getBigInt64(pos,true):view.getBigUint64(pos,true)
                pos+=8
                const radix=t==='o'?8:'xX'.includes(t)?16:10
                const sign=n<0?'-':''
                let digits=(n<0?-n:n).toString(radix)
                if(t==='X')digits=digits.toUpperCase()
                const min=precision===undefined?-1:precision|0
                if(width>0x100000||min>0x100000)throw Error('oversized integer format')
                if(min===0&&!n)digits=''
                digits=digits.padStart(min<0&&pad==='0'?width-sign.length:Math.max(0,min),'0')
                result+=(sign+digits).padStart(width,' ')
                continue
            }
            const v=get(pos);pos+=4
            let part
            if(t==='p')part=v.toString(16).toUpperCase().padStart(8,'0')
            else if(t==='s'||t==='S'){
                part=string(v,t==='s'?wide:!wide)
                if(precision!==undefined)part=part.slice(0,+precision)
            }
            else if(t==='c')part=String.fromCharCode(v)
            else if('iduXx'.includes(t))part='id'.includes(t)?String(v|0):v.toString(t==='u'?10:16)
            else throw Error('format '+format)
            if(t==='X')part=part.toUpperCase()
            if(width>0x100000)throw Error('oversized format')
            if(pad==='0'&&'id'.includes(t)&&part.startsWith('-'))
                part='-'+part.slice(1).padStart(width-1,'0')
            else if(width)part=part.padStart(width,pad)
            result+=part
        }
        result+=tail
        if(stream)return encoder.encode(result)
        if(wide){
            for(let i=0;i<Math.min(limit,result.length);i++)view.setUint16(a+2*i,result.charCodeAt(i),true)
            if(result.length<limit)view.setUint16(a+2*result.length,0,true)
            return result.length>limit?-1:result.length
        }
        // A clipped narrow output may end inside a UTF-8 sequence. Only
        // write directly when the worst-case encoded length fits.
        let n
        const capacity=3*result.length
        if(capacity<=limit&&a+capacity<=guest.length){
            n=encoder.encodeInto(result,guest.subarray(a,a+capacity)).written
        }else{
            const bytes=encoder.encode(result)
            guest.set(bytes.subarray(0,limit),a)
            n=bytes.length
        }
        if(n<limit)guest[a+n]=0
        return n>limit?-1:n
    }
}

// Accept only complete, short ASCII tokens. Up to 15 digits, both the
// integer significand and the power of ten are exact doubles. A single
// division then rounds the decimal once, including signed zero. Leave
// exponents, trailing characters and non-ASCII whitespace to the CRT path.
export function decimalToken(bytes,start,floating,put,end){
    let p=start
    while(bytes[p]===32&&p-start<16)p++
    const negative=bytes[p]===45
    if(negative||bytes[p]===43)p++
    let value=0,scale=1,digits=0,point=false
    for(;;){
        const ch=bytes[p]
        if(ch>=48&&ch<=57){
            if(++digits>15)return
            value=value*10+(ch-48)
            if(point)scale*=10
        }else if(floating&&ch===46&&!point)point=true
        else if(ch===0&&digits)break
        else return
        p++
    }
    if(end)put(end,p)
    return (negative?-value:value)/scale
}

// The input to strncpy can be a fixed-size record without a trailing NUL.
export function copyBounded(bytes,dst,src,count){
    if(!count)return dst
    if(dst+count>bytes.length)throw Error('string destination outside guest')
    let n=0
    while(n<count&&bytes[src+n])n++
    if(n<count&&src+n>=bytes.length)throw Error('string source outside guest')
    bytes.copyWithin(dst,src,src+n)
    if(n<count)bytes.fill(0,dst+n,dst+count)
    return dst
}

// Return a guest byte address, including when the match follows non-ASCII bytes.
export function findByte(bytes,src,code,last){
    const needle=code&255
    let found=0
    for(let i=src;i<bytes.length;i++){
        const ch=bytes[i]
        if(ch===needle){
            found=i
            if(!last)return found
        }
        if(!ch)return found
    }
    throw Error('unterminated guest string')
}
