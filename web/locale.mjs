// Mirrored from runtime/nls_locale.hpp. The Core tests compare every field.
const coreLocaleFields=[
    [0x0001,16,"0409","0809"],
    [0x0002,0,"English (United States)","English (United Kingdom)"],
    [0x0003,0,"ENU","ENG"],
    [0x0005,10,"1","44"],
    [0x0006,0,"United States","United Kingdom"],
    [0x0007,0,"USA","GBR"],
    [0x000b,10,"437","850"],
    [0x000c,0,",",","],
    [0x000d,10,"1","0"],
    [0x000e,0,".","."],
    [0x000f,0,",",","],
    [0x0010,0,"3;0","3;0"],
    [0x0011,10,"2","2"],
    [0x0012,10,"1","1"],
    [0x0013,0,"0123456789","0123456789"],
    [0x0014,0,"$","\xa3"],
    [0x0015,0,"USD","GBP"],
    [0x0016,0,".","."],
    [0x0017,0,",",","],
    [0x0018,0,"3;0","3;0"],
    [0x0019,10,"2","2"],
    [0x001b,10,"0","0"],
    [0x001d,0,"/","/"],
    [0x001e,0,":",":"],
    [0x001f,0,"M/d/yyyy","dd/MM/yyyy"],
    [0x0020,0,"dddd, MMMM d, yyyy","dd MMMM yyyy"],
    [0x0021,10,"0","1"],
    [0x0023,10,"0","1"],
    [0x0025,10,"0","1"],
    [0x0028,0,"AM","AM"],
    [0x0029,0,"PM","PM"],
    [0x0050,0,"",""],
    [0x0051,0,"-","-"],
    [0x0059,0,"en","en"],
    [0x005a,0,"US","GB"],
    [0x1001,0,"English","English"],
    [0x1002,0,"United States","United Kingdom"],
    [0x1003,0,"h:mm:ss tt","HH:mm:ss"],
    [0x1004,10,"1252","1252"],
    [0x100c,10,"6","0"],
    [0x1010,10,"1","1"],
]

function coreEnglish(locale){
    if(!locale||locale===0x400||locale===0x800)return 0x409
    return locale===0x409||locale===0x809?locale:0
}

export function coreLocaleInfo(view,locale,type,out,count,error){
    const fail=code=>{error(code);return 0}
    const id=coreEnglish(locale)
    if(!id||(count|0)<0||count&&!out)return fail(87)
    const row=coreLocaleFields.find(r=>r[0]===(type&65535))
    const number=type&0x20000000
    if(!row||type&0x1fff0000||number&&!row[1])return fail(1004)
    const text=row[id===0x409?2:3],need=number?4:text.length+1
    if(!count)return need
    if(count<need)return fail(122)
    if(out>view.byteLength-need)return fail(87)
    if(number)view.setUint32(out,parseInt(text,row[1]),true)
    else{
        for(let i=0;i<text.length;i++)view.setUint8(out+i,text.charCodeAt(i))
        view.setUint8(out+text.length,0)
    }
    return need
}

// English CP1252, no host locale lookup. Fold case before testing length,
// then use the first case difference only when primary weights tie.
export function coreCompareEnglish(guest,page,locale,flags,a,na,b,nb,error){
    const fail=code=>{error(code);return 0}
    if(!coreEnglish(locale))return fail(87)
    if(flags&~0x1001)return fail(1004)
    function length(p,n){
        if(!p||p>=guest.length)return -1
        if((n|0)<0)return guest.indexOf(0,p)-p
        return n<=guest.length-p?n:-1
    }
    na=length(a,na);nb=length(b,nb)
    if(na<0||nb<0)return fail(87)
    const decode=x=>x<128?x:page.charCodeAt(x-128)
    return coreCompareUnits(i=>decode(guest[a+i]),na,j=>decode(guest[b+j]),nb,flags)
}

function coreCompareUnits(left,na,right,nb,flags){
    const fold=x=>String.fromCharCode(x).toLowerCase().charCodeAt(0)
    let i=0,j=0,secondary=2
    for(;;){
        let x=0,y=0
        while(i<na&&!x)x=left(i++)
        while(j<nb&&!y)y=right(j++)
        if(!x||!y)return x?3:y?1:secondary
        const u=fold(x),v=fold(y)
        if(u!==v)return u<v?1:3
        if(!(flags&1)&&x!==y&&secondary===2)secondary=x===u?1:y===v?3:x<y?1:3
    }
}

// VC71 wrappers truncate positive counts at the first NUL. A terminated
// mapping includes its NUL in both the required and written character count.
export function coreCrtLocale(view,page,ctype){
    const valid=(p,n,width)=>p>0&&n>=0&&n<=Math.floor((view.byteLength-p)/width)
    function length(p,n,width,include){
        n|=0
        if(n < -1 || !valid(p,0,width))return -1
        const limit=Math.floor((view.byteLength-p)/width)
        for(let i=0;i<(n<0?limit:Math.min(n,limit));i++){
            if(!(width===1?view.getUint8(p+i):view.getUint16(p+2*i,true)))return i+Number(include)
        }
        return n>=0&&n<=limit?n:-1
    }
    function read(p,i,width){
        if(width===2)return view.getUint16(p+2*i,true)
        const x=view.getUint8(p+i)
        return x<128?x:page.charCodeAt(x-128)
    }
    function compare(width,locale,flags,a,na,b,nb,cp){
        if(!coreEnglish(locale)||flags&~0x1001||cp&&cp!==1252)return 0
        na=length(a,na,width,false)
        nb=length(b,nb,width,false)
        if(na<0||nb<0)return 0
        return coreCompareUnits(i=>read(a,i,width),na,i=>read(b,i,width),nb,flags)
    }
    function map(width,locale,flags,src,count,dst,cap,cp){
        if(!coreEnglish(locale)||cp&&cp!==1252||![0x100,0x200].includes(flags)||(cap|0)<0)return 0
        const n=length(src,count,width,true)
        if(n<=0)return 0
        if(!cap)return n
        if(cap<n||!valid(dst,n,width))return 0
        if(src!==dst&&Math.abs(src-dst)<n*width)return 0
        for(let i=0;i<n;i++){
            const old=read(src,i,width),s=String.fromCharCode(old)
            const t=flags===0x100?s.toLowerCase():s.toUpperCase()
            const code=t.length===1?t.charCodeAt(0):old
            if(width===2)view.setUint16(dst+2*i,code,true)
            else{
                const idx=page.indexOf(String.fromCharCode(code))
                view.setUint8(dst+i,code<128?code:idx<0?view.getUint8(src+i):128+idx)
            }
        }
        return n
    }
    function type(kind,src,count,dst){
        if(kind!==1)return 0
        const n=(count|0)===-1?length(src,count,2,true):count|0
        if(n<=0||!valid(src,n,2)||!valid(dst,n,2)||Math.abs(src-dst)<n*2)return 0
        for(let i=0;i<n;i++)view.setUint16(dst+2*i,ctype(view.getUint16(src+2*i,true)),true)
        return 1
    }
    return {compare,map,type}
}
