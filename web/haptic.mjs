// NovintHFX i386 value objects. No device, driver or physical output.
const hapticFields={
    Constant:{smoothtime:['i',24]},
    Envelope:{msramp:['i',24],mssustain:['i',28],msdecay:['i',32],force:['d',40,3]},
    ControlBox:{
        pos_min:['d',24,6],pos_max:['d',72,6],stiffness:['d',120,6],
        output:['d',168,6],break_force:['d',216,6],usewall:['b',264,6],
        clampinput:['b',270],clampforce:['b',271],usebreakforce:['b',272],
        nomouseinput:['b',273],msfadetimein:['i',276],msfadetimeout:['i',280]
    }
}
const commonFields={forcescale:['d',8],manualstart:['b',16]}
const vectorOps=new Map([
    ['??4Vect3@NovintHFX@@QAEAAU01@ABU01@@Z','assign'],
    ['??AVect3@NovintHFX@@QAEAANH@Z','index'],
    ['??DVect3@NovintHFX@@QBE?AU01@ABN@Z','multiply'],
    ['?Normalize@Vect3@NovintHFX@@QBE?AU12@XZ','normalize']
])

export function coreHaptic(view,api,self,sp){
    function range(p,size){
        if(!p||p>view.byteLength-size)throw Error('invalid haptic range')
        return p
    }
    const word=i=>view.getUint32(sp+4+i*4,true)
    const read=p=>view.getFloat64(p,true)
    const op=vectorOps.get(api)
    if(op){
        const a=word(0)
        range(self,24)
        if(op==='index')return {n:1,value:(self+8*(a|0))>>>0}
        range(a,24)
        const src=op==='assign'?a:self,dst=op==='assign'?self:a
        const scalar=op==='multiply'?range(word(1),8):0
        let length
        if(op==='normalize'){
            const x=read(src),y=read(src+8),z=read(src+16)
            length=Math.sqrt(x*x+y*y+z*z)
        }
        // Match the three sequential x87 loads and stores, including aliases.
        for(let i=0;i<24;i+=8){
            const v=read(src+i)
            view.setFloat64(dst+i,scalar?v*read(scalar):length===undefined?v:v/length,true)
        }
        return {n:scalar?2:1,value:dst}
    }
    const match=/^[?](GetVarType|GetVar|SetVar)@(Constant|ControlBox|Envelope)EffectParams@NovintHFX@@(.*)$/.exec(api)
    if(!match)return
    const [,method,cls,suffix]=match
    const query=method==='GetVarType',get=method==='GetVar'
    if(query?suffix!=='UBEDPBDPAH@Z':!suffix.startsWith('UAE_NPBD'))return
    const sig=suffix.slice(8,-2)
    const indexed=!query&&sig.startsWith('H')&&sig.length>1
    const type=indexed?sig.slice(1):sig
    const n=2+Number(indexed)+Number(!get&&type==='N')
    const result=value=>({n,value})
    if(!query){
        if(!suffix.endsWith('@Z')||!(get?['AAH','AAM','AAN','AA_N','PAX']:['H','M','N','_N','PAX']).includes(type))return
        const supported=get?(indexed?type==='AAN':['AAH','AA_N','AAN'].includes(type)):
            (indexed?type==='N'||type==='_N'&&cls==='ControlBox':['H','_N','N'].includes(type))
        if(!supported||indexed&&cls==='Constant')return result(0)
    }
    const ptr=range(word(0),1)
    let name=''
    for(let i=0;;i++){
        const ch=view.getUint8(range(ptr+i,1))
        if(!ch)break
        if(i>=32)return result(0)
        name+=String.fromCharCode(ch>=65&&ch<=90?ch+32:ch)
    }
    const fields=hapticFields[cls]
    const field=Object.hasOwn(fields,name)?fields[name]:Object.hasOwn(commonFields,name)?commonFields[name]:null
    if(!field)return result(0)
    const [kind,offset,count=0]=field
    if(query){
        if(word(1))view.setUint32(range(word(1),4),count,true)
        return result(kind.charCodeAt(0))
    }
    const index=indexed?word(1):0
    if(indexed!==!!count||indexed&&index>=count)return result(0)
    const expected={i:'H',d:'N',b:'_N'}[kind]
    if(type!==(get?'AA'+expected:expected))return result(0)
    // The pinned scalar GetVar overloads for class-specific fields only
    // compare names. The two inherited overloads consume the reference.
    if(get&&!indexed&&Object.hasOwn(fields,name))return result(1)
    const size=kind==='d'?8:kind==='i'?4:1
    range(self,offset+(index+1)*size)
    const addr=self+offset+index*size,arg=word(1+Number(indexed))
    if(get&&indexed)view.setFloat64(range(arg,8),read(addr),true)
    else if(kind==='i')view.setUint32(addr,arg,true)
    else if(kind==='d')view.setFloat64(addr,read(get?range(arg,8):sp+(indexed?12:8)),true)
    else if(offset===16){
        const bit=get?view.getUint8(range(arg,1)):arg
        view.setUint8(addr,(view.getUint8(addr)&254)|(bit&1))
    }else view.setUint8(addr,arg)
    return result(1)
}
