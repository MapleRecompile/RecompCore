// Video for Windows, single uncompressed DIB stream on a bounded guest volume.
// Keep a complete RIFF and idx1 after each write so readers never need a host codec.
export function coreAvi({guest,view,get,put,str,video,release,open,commit,close,limit}){
    const unsupported=0x80044065,badFormat=0x80044066,badFlags=0x80044069
    const badParam=0x8004406a,badSize=0x8004406b,badHandle=0x8004406c
    const fileWrite=0x8004406e,fileOpen=0x8004406f,noCodec=0x80044071
    const vids=0x73646976,dib=0x20424944
    const valid=(p,n)=>p>0&&p<=guest.length-n
    const state=p=>video.objects.get(p)?.avi
    let refs=0
    function object(type,names,widths,record,run,dispose){
        const ptr=video.object(type,('QueryInterface AddRef Release '+names).split(' '),[3,1,1,...widths],run)
        Object.assign(video.objects.get(ptr),{avi:record,dispose(){try{dispose()}finally{release(ptr)}}})
        return ptr
    }
    function createFile(out,path,mode,cls){
        if(!refs||!valid(out,4)||!valid(path,1))return badParam
        if(cls||!(mode&0x1000)||![1,2].includes(mode&3)||mode&~0x1073)return unsupported
        let name
        try{name=str(path)}catch{return badParam}
        if(!name)return badParam
        const file=open(name)
        if(!file)return fileOpen
        const record={file}
        const id=object('IAVIFile','Info GetStream CreateStream WriteData ReadData EndRecord DeleteStream',
            [3,4,3,4,4,1,3],record,(i,...args)=>i===5?createStream(id,...args,true):unsupported,()=>close(file))
        put(out,id)
        return 0
    }
    function createStream(id,out,info,wide=false){
        const owner=state(id)
        if(!owner?.file)return badHandle
        if(!valid(out,4)||!valid(info,wide?204:140))return badParam
        if(owner.stream||get(info)!==vids||get(info+28)||get(info+32)||get(info+48))return unsupported
        const scale=get(info+20),rate=get(info+24),width=get(info+60),height=get(info+64)
        if(!scale||!rate||!width||!height||width>32767||height>32767||
           get(info+52)||get(info+56)||1e6*scale/rate>0xffffffff)return badFormat
        const stream={owner,scale,rate,width,height,count:0}
        const ptr=object('IAVIStream','Create Info FindSample ReadFormat SetFormat Read Write Delete ReadData WriteData SetInfo',
            [3,3,3,4,4,7,8,3,4,4,3],stream,(i,...args)=>{
                if(i===7)return format(ptr,...args)
                if(i===9)return write(ptr,...args)
                return i===5?-1:unsupported
            },()=>video.drop(id))
        video.objects.get(id).refs++
        owner.stream=ptr
        put(out,ptr)
        return 0
    }
    function options(hwnd,flags,n,streams,opts){
        if(n!==1||!valid(streams,4)||!state(get(streams))?.owner||!valid(opts,4))return 0
        const p=get(opts)
        if(!valid(p,44)||get(p+24)||get(p+32))return 0
        // Deterministic headless selection. Never claim to have run a UI.
        guest.fill(0,p,p+44)
        put(p,vids);put(p+4,dib);put(p+12,0xffffffff);put(p+20,8)
        return 1
    }
    function compressed(out,ptr,opt,cls){
        if(!state(ptr)?.owner)return badHandle
        if(!valid(out,4)||!valid(opt,44))return badParam
        if(cls||get(opt)!==vids||get(opt+4)!==dib||get(opt+24)||get(opt+32))return noCodec
        video.objects.get(ptr).refs++
        put(out,ptr)
        return 0
    }
    function format(ptr,pos,p,size){
        const s=state(ptr)
        if(!s?.owner)return badHandle
        if(pos||s.count)return unsupported
        if(size!==40||!valid(p,size))return badParam
        const bits=view.getUint16(p+14,true)
        if(get(p)!==40||get(p+4)!==s.width||get(p+8)!==s.height||view.getUint16(p+12,true)!==1||
           ![24,32].includes(bits)||get(p+16)||get(p+32))return badFormat
        const bytes=Math.ceil(s.width*bits/32)*4*s.height
        if(bytes+256>limit||get(p+20)&&get(p+20)!==bytes)return badSize
        const next={...s,bytes,bitmap:guest.slice(p,p+40)}
        if(!store(next))return fileWrite
        Object.assign(s,next)
        return 0
    }
    function store(s,p){
        const {width,height,scale,rate,count,bytes,bitmap,owner:{file}}=s
        const stride=8+bytes,index=224+count*stride,length=index+8+16*count
        if(length>limit)return false
        const data=new Uint8Array(length),v=new DataView(data.buffer)
        const word=(i,x)=>v.setUint32(i,x,true)
        const tag=(i,t)=>{for(let k=0;k<4;k++)data[i+k]=t.charCodeAt(k)}
        tag(0,'RIFF');word(4,length-8);tag(8,'AVI ')
        tag(12,'LIST');word(16,192);tag(20,'hdrl')
        tag(24,'avih');word(28,56)
        word(32,Math.round(1e6*scale/rate));word(36,Math.min(0xffffffff,Math.ceil(stride*rate/scale)))
        word(44,16);word(48,count);word(56,1);word(60,bytes);word(64,width);word(68,height)
        tag(88,'LIST');word(92,116);tag(96,'strl')
        tag(100,'strh');word(104,56);word(108,vids);word(112,dib)
        word(128,scale);word(132,rate);word(140,count);word(144,bytes);word(148,0xffffffff)
        word(160,width+65536*height)
        tag(164,'strf');word(168,40);data.set(bitmap,172);word(192,bytes)
        tag(212,'LIST');word(216,index-220);tag(220,'movi')
        if(count){
            const at=index-stride
            if(file.f.size!==232+(count-1)*(stride+16))return false
            data.set(file.f.data.subarray(224,at),224)
            tag(at,'00db');word(at+4,bytes);data.set(guest.subarray(p,p+bytes),at+8)
        }
        tag(index,'idx1');word(index+4,count*16)
        for(let i=0;i<count;i++){
            const off=index+8+16*i
            tag(off,'00db');word(off+4,16);word(off+8,4+i*stride);word(off+12,bytes)
        }
        return commit(file,data)
    }
    function write(ptr,start,n,p,size,flags,samples,written){
        const s=state(ptr)
        if(!s?.owner)return badHandle
        if(!s.bitmap)return badFormat
        if(n!==1||start!==s.count&&start!==0xffffffff)return unsupported
        if(flags&~16)return badFlags
        if(size!==s.bytes)return badSize
        if(!valid(p,size)||samples&&!valid(samples,4)||written&&!valid(written,4))return badParam
        if(!store({...s,count:s.count+1},p))return fileWrite
        s.count++
        if(samples)put(samples,1)
        if(written)put(written,size)
        return 0
    }
    return {init(){refs++},exit(){if(refs)refs--},createFile,createStream,options,compressed,format,write}
}
