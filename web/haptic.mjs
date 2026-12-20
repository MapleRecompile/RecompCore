// NovintHFX i386 value objects. No device, driver or physical output.
// [name, type, offset, default text, element count]. The same description
// drives the constructor, static information and typed field accessors.
const inherited=[['forceScale','d',8,'1.0f'],['manualStart','b',16,'false']]
const defaults={
    Constant:[['smoothTime','i',24,'10']],
    Envelope:[['msRamp','i',24,'0'],['msSustain','i',28,'0'],['msDecay','i',32,'0'],
        ['force','d',40,'0.0f, 0.0f, 1.0f',3]],
    ControlBox:[
        ['pos_min','d',24,'-0.025, -0.025, -0.035, 0.025, 0.025, 0.005',6],
        ['pos_max','d',72,'-0.050, -0.050, -0.060, 0.050, 0.050, 0.030',6],
        ['stiffness','d',120,'1.0f, 1.0f, 1.0f, 1.0f, 1.0f, 1.0f',6],
        ['output','d',168,'-1.0f, -1.0f, -1.0f, 1.0f, 1.0f, 1.0f',6],
        ['break_force','d',216,'1.0f, 1.0f, 1.0f, 1.0f, 1.0f, 1.0f',6],
        ['useWall','b',264,'true, true, true, true, true, true',6],
        ['clampInput','b',270,'true'],['clampForce','b',271,'false'],
        ['useBreakForce','b',272,'false'],['noMouseInput','b',273,'true'],
        ['msFadeTimeIn','i',276,'10'],['msFadeTimeOut','i',280,'10']
    ]
}
const fieldMap=list=>Object.fromEntries(list.map(([name,type,offset,,count])=>[name.toLowerCase(),[type,offset,count]]))
const hapticFields=Object.fromEntries(Object.entries(defaults).map(([cls,list])=>[cls,fieldMap(list)]))
const commonFields=fieldMap(inherited)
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

// The three class tables and descriptors live outside the thread-swapped TEB.
// Populate lazily so clients that never construct parameters need no storage.
export function coreHapticObjects(guest,view,base,symbols,release,deletePC){
    const classes=['Constant','ControlBox','Envelope'],sizes=[32,288,64]
    const table=i=>base+i*1024
    const get=p=>view.getUint32(p,true),put=(p,x)=>view.setUint32(p,x,true)
    const standard='UBEPBDXZ',info='UAEPAUParamsStaticClass@2@XZ'
    const baseApi='@BaseEffectParams@NovintHFX@@'
    const assign='?SetVar'+baseApi+'UAE_NPBD0@Z',command='?RunSetCommand'+baseApi+'UAE_NPAD@Z'
    const dtor='??1BaseEffectParams@NovintHFX@@UAE@XZ'
    const slots=['HPAX','HH','HM','H_N','HN','PAX','H','M','_N','N',
        'HPAX','HAAH','HAA_N','HAAN','HAAM','PAX','AAH','AA_N','AAN','AAM']
    const wrappers=[4,9,6,11,3,8,5,10,16,21,15,20,13,18,14,19]
    function check(p,n){
        if(!p||p>guest.length-n)throw Error('invalid haptic object range')
        return p
    }
    function initialize(i){
        const vt=table(i),cls=classes[i],suffix='@'+cls+'EffectParams@NovintHFX@@'
        if(get(vt))return vt
        const pc=name=>{
            const address=symbols.get('novinthfx.dll!'+name)
            if(!address)throw Error('missing haptic import '+name)
            return address
        }
        const methods=[pc(command),pc('?StandardEffectName'+suffix+standard)]
        slots.forEach((sig,j)=>methods.push(pc((j<10?'?SetVar':'?GetVar')+suffix+'UAE_NPBD'+sig+'@Z')))
        for(const target of wrappers)methods.push(methods[target])
        methods.push(deletePC+i*16,pc(assign),pc('?GetVarType'+suffix+'UBEDPBDPAH@Z'),pc('?GetStaticInfoClass'+suffix+info))
        const fields=[...inherited,...defaults[cls]],desc=vt+176,vec=desc+12,first=vec+28
        const end=first+16*fields.length
        let cursor=end
        const strings=new Map()
        function text(s){
            if(strings.has(s))return strings.get(s)
            const start=cursor
            if(start+s.length+1>vt+1024)throw Error('haptic descriptor overflow')
            for(const ch of s)guest[cursor++]=ch.charCodeAt(0)
            guest[cursor++]=0
            strings.set(s,start)
            return start
        }
        guest.fill(0,vt,vt+1024)
        put(desc+4,vec);put(desc+8,text('BaseEffectParams'))
        put(vec,vec+24);put(vec+24,vec)
        put(vec+12,first);put(vec+16,end);put(vec+20,end)
        fields.forEach(([name,type,,initial,count],j)=>{
            const p=first+16*j
            put(p,text(name));put(p+4,text(initial));put(p+8,type.charCodeAt(0));put(p+12,count||0)
        })
        methods.forEach((address,j)=>put(vt+4*j,address))
        return vt
    }
    function store(self,[kind,offset],index,x){
        if(kind==='d')view.setFloat64(self+offset+8*index,x,true)
        else if(kind==='i')put(self+offset,x)
        else if(offset===16)guest[self+16]=(guest[self+16]&254)|Number(x)
        else guest[self+offset+index]=Number(x)
    }
    function construct(i,self){
        check(self,sizes[i])
        put(self,initialize(i));put(self+20,0)
        for(const [,type,offset,initial] of [...inherited,...defaults[classes[i]]]){
            initial.split(', ').forEach((v,j)=>store(self,[type,offset],j,type==='b'?v==='true':parseFloat(v)))
        }
    }
    function destroy(self){
        check(self,24)
        initBase()
        put(self,table(3))
        const name=get(self+20)
        if(name)release(name)
    }
    function deleting(i,self,flags){
        const array=flags&2,p=array?check(self-4,4):self,count=array?get(p):1
        check(self,count*sizes[i])
        for(let j=count;j>0;j--)destroy(self+(j-1)*sizes[i])
        if(flags&1)release(p)
        return p
    }
    function str(p){
        check(p,1)
        const end=guest.subarray(p,p+32768).indexOf(0)
        if(end<0)throw Error('unterminated haptic string')
        return String.fromCharCode(...guest.subarray(p,p+end))
    }
    function parse(self,name,value,token,index=0){
        const cls=classes.find((_,i)=>get(self)===table(i))
        if(!cls)throw Error('unsupported haptic parameter class')
        const field=hapticFields[cls][name]??commonFields[name]
        if(!Array.isArray(field))return 0
        const [type,,count=0]=field
        if(token&&token!==(count?'n':'')+type||index<0||index>=(count||1))return 0
        check(self,sizes[classes.indexOf(cls)])
        // The locked parser replaces the first comma in its temporary copy
        // with NUL, then rechecks the same cursor before the next iteration.
        if(!token&&count){
            if(!value.includes(','))return 0
            if(type==='b'&&/^[tf]/.test(value))return 0
        }
        let x
        if(type==='d'){x=parseFloat(value);if(Number.isNaN(x))x=0}
        if(type==='i')x=parseInt(value,10)||0
        if(type==='b'){
            if(token)x=parseInt(value,10)===1
            else if(value[0]==='t'||value[0]==='f')x=value[0]==='t'
            else if(/^[0-9.]/.test(value))x=!!parseInt(value,10)
            else return 0
        }
        store(self,field,index,x)
        return 1
    }
    function run(self,p){
        const input=str(p)
        let at=0
        function part(){
            const start=at
            while(at<input.length&&!/[\r\n ]/.test(input[at]))at++
            if(input[at]!==' ')return
            guest[p+at++]=0
            return input.slice(start,at-1)
        }
        const token=part(),name=token&&part()
        if(!name)return 0
        const item=token.startsWith('n')?part():'0'
        if(item===undefined)return 0
        return parse(self,name.toLowerCase(),input.slice(at),token,parseInt(item,10)||0)
    }
    function invoke(api,self,a,b){
        if(api===dtor){destroy(self);return {n:0,value:0}}
        if(api===assign||api===command){
            check(self,24)
            return api===assign?{n:2,value:parse(self,str(a).toLowerCase(),str(b))}:{n:1,value:run(self,a)}
        }
        for(const [i,cls] of classes.entries()){
            const suffix=cls+'EffectParams@NovintHFX@@'
            if(api==='??0'+suffix+'QAE@XZ'){construct(i,self);return {n:0,value:self}}
            if(api==='?StandardEffectName@'+suffix+standard){
                check(self,24)
                initBase()
                return {n:0,value:get(self+20)||base+3*1024+176}
            }
            if(api==='?GetStaticInfoClass@'+suffix+info)return {n:0,value:initialize(i)+176}
        }
    }
    function initBase(){
        if(guest[table(3)+176]===65)return
        guest.fill(0,table(3),table(3)+176)
        guest.set([65,110,99,104,111,114,0],table(3)+176)
    }
    return {invoke,deleting}
}
