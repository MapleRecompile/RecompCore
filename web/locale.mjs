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
    const fold=x=>String.fromCharCode(x).toLowerCase().charCodeAt(0)
    let i=0,j=0,secondary=2
    for(;;){
        let x=0,y=0
        while(i<na&&!x)x=decode(guest[a+i++])
        while(j<nb&&!y)y=decode(guest[b+j++])
        if(!x||!y)return x?3:y?1:secondary
        const u=fold(x),v=fold(y)
        if(u!==v)return u<v?1:3
        if(!(flags&1)&&x!==y&&secondary===2)secondary=x===u?1:y===v?3:x<y?1:3
    }
}
