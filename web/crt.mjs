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
