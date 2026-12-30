export function coreFileTime(ms) {
    return (BigInt(ms) + 11644473600000n) * 10000n
}
export function coreSeek32(file, distance, origin) {
    const pos = (origin===2 ? file.f.size : origin===1 ? file.pos : 0) + (distance|0)
    if(pos<0) throw Error('negative seek')
    return pos
}
export function coreDigit(c) { return +(c>=48 && c<=57) }
// C-locale subset of the MSVCRT wide classification masks.
export function coreWideClass(api,word){
    const c=word&65535
    if(c>=128)return 0
    const alpha=c>=65&&c<=90?1:c>=97&&c<=122?2:0
    switch(api){
    case 'iswalpha':return alpha?0x100|alpha:0
    case 'iswdigit':return coreDigit(c)*4
    case 'iswspace':return coreSpace(c)*8
    case 'iswpunct':return c>=33&&c<=126&&!alpha&&!coreDigit(c)?16:0
    default:throw Error('unknown wide class '+api)
    }
}

export function coreStreamRead(guest,stream,out,size,count,read,error){
    if(!size||!count)return 0
    if(!stream?.stream||!stream.f){error(9);return 0}
    const bytes=size*count
    if(!coreGuestRange(guest,out,bytes)){stream.error=true;error(22);return 0}
    const got=read(stream,bytes,guest,out)
    if(got<bytes)stream.eof=true
    return Math.floor(got/size)
}

export function coreSpace(c) { return +(c===32 || c>=9 && c<=13) }

// Slot identity belongs to the process. Values belong to the current thread.
export class CoreTLS {
    constructor(thread,error){this.thread=thread;this.error=error;this.slots=new Map()}
    alloc(){
        for(let i=0;i<1088;i++)if(!this.slots.has(i)){
            this.slots.set(i,new Map())
            return i
        }
        this.error(8)
        return 0xffffffff
    }
    invalid(){this.error(87);return 0}
    free(i){return this.slots.delete(i)?1:this.invalid()}
    get(i){
        if(!this.slots.has(i))return this.invalid()
        this.error(0)
        return this.slots.get(i).get(this.thread())??0
    }
    set(i,value){
        if(!this.slots.has(i))return this.invalid()
        this.slots.get(i).set(this.thread(),value)
        return 1
    }
    exit(id){for(const slot of this.slots.values())slot.delete(id)}
}

// Guest RTL_CRITICAL_SECTION layout, shared by all cooperative threads.
// A blocked caller acquires only when the scheduler restores that caller.
export function coreCriticalSection(api,address,guest,get,put,threads){
    if(!coreGuestRange(guest,address,24))throw Error('invalid critical section')
    if(api==='InitializeCriticalSection'){
        guest.fill(0,address,address+24)
        put(address+4,-1)
        return 0
    }
    if(api==='DeleteCriticalSection')return 0 // no host allocation
    const depth=get(address+8),owner=get(address+12)
    if(api==='LeaveCriticalSection'){
        if(!depth||owner!==threads.id)throw Error('unbalanced critical section')
        put(address+4,get(address+4)-1)
        put(address+8,depth-1)
        if(depth===1)put(address+12,0)
        return 0
    }
    if(api!=='EnterCriticalSection'&&api!=='TryEnterCriticalSection')throw Error(api)
    if(depth&&owner!==threads.id){
        if(api==='EnterCriticalSection')threads.block(id=>{
            if(get(address+8))return
            put(address+4,0);put(address+8,1);put(address+12,id)
            return 1
        })
        return 0
    }
    put(address+4,get(address+4)+1)
    put(address+8,depth+1)
    put(address+12,threads.id)
    return 1
}

export function coreSignalSync(api,h,threads,count,previous,view){
    if(api==='SetEvent'||api==='ResetEvent'){
        if(h?.kind!=='CreateEventA')return 6
        h.signaled=api==='SetEvent'
        if(!h.signaled)return 0
    }else if(api==='ReleaseMutex'){
        if(h?.kind!=='CreateMutexA')return 6
        if(!h.locked||h.owner!==threads.id)return 288
        if(--h.locked)return 0
        h.owner=0
    }else if(api==='ReleaseSemaphore'){
        const error=coreReleaseSemaphore(h,count,previous,view)
        if(error)return error
    }else throw Error(api)
    threads.notify(h)
    return 0
}

export function coreReleaseSemaphore(h,n,previous=0,view){
    if(h?.kind!=='CreateSemaphoreA')return 6
    if((n|0)<=0)return 87
    if(h.count+n>h.max)return 298
    if(previous){
        if(!view||!coreGuestRange(view,previous,4))return 998
        view.setUint32(previous,h.count,true)
    }
    h.count+=n
    return 0
}

export function coreThreadExit(handles,id){
    for(const h of handles.values()){
        if(h?.kind==='CreateMutexA' && h.owner===id && h.locked){
            h.locked=h.owner=0
            h.abandoned=true
        }
    }
}

// A null high pointer selects the signed 32-bit distance form.
export function coreSeek(file,low,high,origin){
    if(!file?.f)return {error:6}
    if(![0,1,2].includes(origin))return {error:87}
    const base=origin===2?file.f.size:origin===1?file.pos:0
    const distance=high==null?(low|0):(high|0)*4294967296+(low>>>0)
    if(!Number.isSafeInteger(distance))return {error:87}
    const pos=base+distance
    if(pos<0)return {error:131}
    if(!Number.isSafeInteger(pos) || (high==null && pos>0xffffffff))return {error:87}
    return {pos}
}

// The optional high word is both input and output. Validate it before any
// mutation, including when the low word happens to equal INVALID_SET_FILE_POINTER.
export function coreSetFilePointer(file,low,highPtr,origin,view,error){
    const fail=code=>{error(code);return 0xffffffff}
    if(!file?.f)return fail(6)
    if(highPtr && (highPtr<0||highPtr+4>view.byteLength))return fail(998)
    const high=highPtr?view.getUint32(highPtr,true):null
    const result=coreSeek(file,low,high,origin)
    if(result.error)return fail(result.error)
    if(highPtr)view.setUint32(highPtr,Math.floor(result.pos/4294967296),true)
    file.pos=result.pos
    const value=result.pos>>>0
    if(value===0xffffffff)error(0)
    return value
}

export function coreRegString(bytes,type,data,size,{get,put,guest}){
    if(data&&!size)return 87
    if(type&&!coreGuestRange(guest,type,4)||size&&!coreGuestRange(guest,size,4))return 998
    const required=bytes.length+1,capacity=size&&get(size)
    if(data&&capacity>=required&&!coreGuestRange(guest,data,required))return 998
    if(type)put(type,1)
    if(size)put(size,required)
    if(data){
        if(capacity<required)return 234
        guest.set(bytes,data)
        guest[data+bytes.length]=0
    }
    return 0
}

// Process-local ANSI HKCU. Handles store paths so restoring a checkpoint
// never depends on object identity between the key and handle tables.
export function coreUserRegistry(guest,{handles,next,put,get}){
    const root=0x80000001,keys=new Map()
    const owns=id=>id===root||handles.get(id)?.userKey!==undefined
    function name(p,limit){
        if(!p)return ''
        if(!coreGuestRange(guest,p,1))return null
        const bytes=guest.subarray(p,p+limit+1),end=bytes.indexOf(0)
        if(end<0)return null
        return String.fromCharCode(...bytes.subarray(0,end)).replace(/[A-Z]/g,c=>c.toLowerCase())
    }
    function open(parent,path,access,out,create=false,disposition=0){
        if(!owns(parent))return 6
        if(!out)return 87
        if(!coreGuestRange(guest,out,4)||disposition&&!coreGuestRange(guest,disposition,4))return 998
        const sub=name(path,16383)
        if(sub===null)return 998
        const parts=sub.split('\\').filter(Boolean)
        if(parts.some(x=>x.length>255))return 87
        let key=parent===root?'':handles.get(parent).userKey
        const chain=[]
        for(const part of parts){
            key=key?key+'\\'+part:part
            chain.push(key)
        }
        if(!key){
            if(create)return 87
            put(out,root)
            return 0
        }
        if(key.split('\\').length>512)return 87
        const exists=keys.has(key)
        if(!create&&!exists)return 2
        if(create&&!exists){
            if(parent!==root&&!(handles.get(parent).access&4))return 5
            if(chain.filter(k=>!keys.has(k)).length>32)return 87
            for(const k of chain)if(!keys.has(k))keys.set(k,new Map())
        }
        const id=next()
        handles.set(id,{userKey:key,access})
        put(out,id)
        if(disposition)put(disposition,exists?2:1)
        return 0
    }
    function set(id,p,reserved,type,data,size){
        const h=handles.get(id),values=keys.get(h?.userKey)
        if(!values)return 6
        if(!(h.access&2))return 5
        if(reserved||![1,3,4].includes(type)||type===4&&size!==4)return 87
        const key=name(p,16383)
        if(key===null||size&&!coreGuestRange(guest,data,size))return 998
        const bytes=new Uint8Array(size+(type===1&&(!size||guest[data+size-1]!==0)?1:0))
        bytes.set(guest.subarray(data,data+size))
        values.set(key,{type,bytes})
        return 0
    }
    function query(id,p,reserved,type,data,size){
        const h=handles.get(id),values=keys.get(h?.userKey)
        if(!values)return 6
        if(!(h.access&1))return 5
        if(reserved||data&&!size)return 87
        const key=name(p,16383)
        if(key===null)return 998
        const value=values.get(key)
        if(!value)return 2
        if(type&&!coreGuestRange(guest,type,4)||size&&!coreGuestRange(guest,size,4))return 998
        const n=value.bytes.length,capacity=size&&get(size)
        if(data&&capacity>=n&&!coreGuestRange(guest,data,n))return 998
        if(type)put(type,value.type)
        if(size)put(size,n)
        if(data){
            if(capacity<n)return 234
            guest.set(value.bytes,data)
        }
        return 0
    }
    function close(id){
        if(!owns(id))return 6
        if(id!==root)handles.delete(id)
        return 0
    }
    return {keys,owns,open,set,query,close}
}

export class CoreApartments {
    constructor(){this.threads=new Map()}
    init(id,flags){
        if(flags&~14)return 0x80070057
        const mode=flags&2, prior=this.threads.get(id)
        if(prior){
            if(prior.mode!==mode)return 0x80010106
            prior.refs++
            return 1
        }
        this.threads.set(id,{mode,refs:1})
        return 0
    }
    uninit(id){
        const prior=this.threads.get(id)
        if(prior && !--prior.refs)this.threads.delete(id)
    }
    exit(id){this.threads.delete(id)}
}

export function coreAllocBstr(guest,alloc,src,chars){
    if(!Number.isInteger(chars)||chars>0x7ffffffc||chars<0)return 0
    const n=chars*2
    if(n+6>guest.length||src<0||src+n>guest.length)return 0
    let raw
    try{raw=alloc(n+6)}
    catch(e){if(e.message?.startsWith('heap exhausted'))return 0;throw e}
    if(!raw)return 0
    new DataView(guest.buffer,guest.byteOffset,guest.length).setUint32(raw,n,true)
    if(src)guest.copyWithin(raw+4,src,src+n)
    else guest.fill(0,raw+4,raw+4+n)
    guest.fill(0,raw+4+n,raw+6+n)
    return raw+4
}

function validBstr(view,ptr,allocationSize){
    if(ptr<4||ptr+2>view.byteLength)return false
    const n=view.getUint32(ptr-4,true)
    return !(n&1)&&ptr+n+2<=view.byteLength&&(!allocationSize||allocationSize(ptr-4)>=n+6)
        &&view.getUint16(ptr+n,true)===0
}

export function coreClearVariant(guest,p,release,interfaces,allocationSize){
    if(!p||p<0||p+16>guest.length)return 0x80070057
    const view=new DataView(guest.buffer,guest.byteOffset,guest.length)
    const type=view.getUint16(p,true),ptr=view.getUint32(p+8,true)
    const byRef=!!(type&0x4000),base=type&0x3fff
    const scalar=[0,1,2,3,4,5,6,7,8,9,10,11,13,14,16,17,18,19,20,21,22,23]
    if(type&0x8000 || !(scalar.includes(base) || byRef && (base===12 || base&0x2000)))
        return 0x80020008
    if(type===8 && ptr && !validBstr(view,ptr,allocationSize))return 0x80070057
    const owned=(type===9||type===13)&&ptr
    if(owned && !interfaces?.has(ptr))return 0x80004002
    // Mark empty before Release, which can re-enter the guest.
    guest.fill(0,p,p+16)
    if(type===8 && ptr)release(ptr-4)
    if(owned)interfaces.drop(ptr)
    return 0
}

// Process heap and PAGE_READWRITE regions backed by a consumer's Wasm allocator.
export function coreMemory(guest,{alloc,release},error){
    const processHeap=0x100, regions=new Map(), blocks=new Set()
    function fail(code){error(code);return 0}
    function reserve(size){
        if(size>=guest.length)return 0
        try{return alloc(size)}
        catch(e){if(!e?.message?.startsWith('heap exhausted'))throw e;return 0}
    }
    // Wasm linear memory cannot enforce page faults. Track guest commitment
    // per page so recommitting a mixed range preserves live pages only.
    const page=4096
    const pageAccess=(region,i)=>region.protection?.[i]??(region.pages?.[i]===0?0:4)
    function changePages(a,b,commit){
        for(const [base,region] of regions){
            if(a<base||a>=base+region.size)continue
            if(region.mapping)return fail(487)
            if(!b&&a===base&&!commit)b=region.size
            if(!b||b>base+region.size-a)return fail(487)
            // Older checkpoints zeroed reservations eagerly.
            const pages=region.pages??=new Uint8Array(region.size/page).fill(1)
            const first=Math.floor((a-base)/page),end=Math.ceil((a+b-base)/page)
            for(let i=first;i<end;i++){
                if(!commit||!pages[i])guest.fill(0,base+i*page,base+(i+1)*page)
                if(region.protection&&(!commit||!pages[i]))region.protection[i]=commit?4:0
                pages[i]=+commit
            }
            return commit?base+first*page:1
        }
        return fail(487)
    }
    return {
        processHeap,regions,blocks,
        heapAlloc(heap,flags,n){
            if(heap!==processHeap||flags&~9)return fail(87)
            const ptr=reserve(Math.max(1,n))
            if(!ptr)return 0
            if(flags&8)guest.fill(0,ptr,ptr+n)
            blocks.add(ptr)
            return ptr
        },
        heapFree(heap,flags,ptr){
            if(heap!==processHeap||flags&~1||!blocks.delete(ptr))return fail(87)
            release(ptr)
            return 1
        },
        virtualAlloc(a,b,c,d){
            if(!b||d!==4||!c||c&~0x3000)return fail(87)
            if(a)return c===0x1000?changePages(a,b,true):fail(487)
            const size=Math.ceil(b/page)*page
            if(size>guest.length)return fail(8)
            const raw=reserve(size+65535)
            if(!raw)return fail(8)
            const value=Math.ceil(raw/65536)*65536
            if(value+size>guest.length){release(raw);return fail(8)}
            const pages=new Uint8Array(size/page)
            if(c&0x1000)pages.fill(1)
            regions.set(value,{raw,size,pages})
            guest.fill(0,value,value+size)
            return value
        },
        // Anonymous, read-only file mappings. Keep the backing file alive in
        // the checkpoint graph even after both guest handles have been closed.
        fileMappings(handles,next,fs){
            const granule=65536
            function create(id,security,protect,high,low,name){
                const file=handles.get(id)
                if(!file?.f||file.stream)return fail(6)
                if(security||name||protect!==2)return fail(87)
                if(!(file.access&0x90000001))return fail(5)
                const length=file.f.size
                if(!Number.isSafeInteger(length)||length<=0)return fail(1006)
                const maximum=high*4294967296+low
                if(maximum>length)return fail(5)
                const handle=next()
                handles.set(handle,{kind:'fileMapping',source:file.f,maximum:maximum||length})
                return handle
            }
            function map(id,access,high,low,count){
                const mapping=handles.get(id)
                if(mapping?.kind!=='fileMapping')return fail(6)
                if(access!==4)return fail(5)
                if(low%granule)return fail(1132)
                const offset=high*4294967296+low
                if(offset>=mapping.maximum||count>mapping.maximum-offset)return fail(87)
                const bytes=count||mapping.maximum-offset
                const capacity=Math.ceil(bytes/granule)*granule
                const raw=reserve(capacity+granule-1)
                if(!raw)return fail(8)
                const base=Math.ceil(raw/granule)*granule
                try{
                    if(base+capacity>guest.length)return fail(8)
                    // The archive reader uses a per-handle cursor and caps a
                    // single read. A view must not advance the caller's cursor.
                    const cursor={f:mapping.source,pos:offset}
                    for(let at=0;at<bytes;){
                        const n=Math.min(bytes-at,4194304)
                        if(fs.readInto(cursor,n,guest,base+at)!==n)return fail(30)
                        at+=n
                    }
                    guest.fill(0,base+bytes,base+capacity)
                    const size=Math.ceil(bytes/page)*page
                    regions.set(base,{raw,size,mapping,protection:new Uint8Array(size/page).fill(2)})
                    return base
                }catch(e){
                    if(!Number.isInteger(e?.win32Error)||e.win32Error<=0)throw e
                    return fail(e.win32Error)
                }finally{
                    if(!regions.has(base))release(raw)
                }
            }
            function unmap(base){
                const region=regions.get(base)
                if(!region?.mapping)return fail(87)
                regions.delete(base)
                release(region.raw)
                return 1
            }
            function active(file){
                if(!file)return false
                for(const h of handles.values())if(h?.kind==='fileMapping'&&h.source===file)return true
                for(const region of regions.values())if(region.mapping?.source===file)return true
                return false
            }
            return {create,map,unmap,active}
        },
        executable(address){
            for(const [base,region] of regions){
                if(address>=base&&address<base+region.size)
                    return [16,32,64].includes(pageAccess(region,Math.floor((address-base)/page)))
            }
            return false
        },
        // Outside tracked regions only linear memory bounds are known.
        badPointer(address,size,write){
            if(size===0)return 0
            if(!coreGuestRange(guest,address,size))return 1
            for(const [base,region] of regions){
                const lo=Math.max(address,base),hi=Math.min(address+size,base+region.size)
                if(lo>=hi)continue
                for(let i=Math.floor((lo-base)/page);i*page<hi-base;i++){
                    const access=pageAccess(region,i)
                    if(access!==4&&access!==64&&(write||access!==2&&access!==32))return 1
                }
            }
            return 0
        },
        // Private reservations and file views. Other queries can be served by
        // its loader. These attributes do not restrict direct Wasm accesses.
        virtualQuery(address,out,length){
            if(length<28||!coreGuestRange(guest,out,28)||address>=guest.length)return fail(87)
            for(const [base,region] of regions){
                if(address<base||address>=base+region.size)continue
                const first=Math.floor((address-base)/page)
                const access=i=>pageAccess(region,i)
                const protection=access(first)
                let end=first+1
                while(end<region.size/page&&access(end)===protection)end++
                const view=new DataView(guest.buffer,guest.byteOffset+out,28)
                const fields=[base+first*page,base,region.mapping?2:4,(end-first)*page,
                              protection?0x1000:0x2000,protection,region.mapping?0x40000:0x20000]
                fields.forEach((v,i)=>view.setUint32(i*4,v,true))
                return 28
            }
            return fail(487)
        },
        virtualProtect(address,size,protection,old){
            if(!size||!coreGuestRange(guest,old,4)||![1,2,4,16,32,64].includes(protection))return fail(87)
            for(const [base,region] of regions){
                if(address<base||address>=base+region.size)continue
                if(size>base+region.size-address)return fail(487)
                const first=Math.floor((address-base)/page),end=Math.ceil((address-base+size)/page)
                if(region.mapping&&protection!==1&&protection!==2)return fail(5)
                if(region.pages?.subarray(first,end).includes(0))return fail(487)
                const access=region.protection??=(region.pages?region.pages.map(v=>v?4:0):
                    new Uint8Array(region.size/page).fill(4))
                new DataView(guest.buffer,guest.byteOffset+old,4).setUint32(0,access[first],true)
                access.fill(protection,first,end)
                return 1
            }
            return fail(487)
        },
        virtualFree(a,b,c){
            if(c===0x4000)return changePages(a,b,false)
            if(c!==0x8000||b||!regions.has(a)||regions.get(a).mapping)return fail(87)
            release(regions.get(a).raw)
            regions.delete(a)
            return 1
        }
    }
}

// The handles Map is also serialized by the diagnostic checkpoint. Keep all
// object references in that graph so aliases survive a V8 round trip.
export function coreOpenSync(handles,next,kind,name,create,error){
    if(name){
        for(const value of handles.values()){
            if(value?.syncName!==name)continue
            if(value.kind!==kind){error(6);return 0}
            const id=next()
            value.refs++
            handles.set(id,value)
            error(183)
            return id
        }
    }
    const object=create()
    if(!object){error(87);return 0}
    const id=next()
    handles.set(id,{...object,kind,syncName:name,refs:1})
    error(0)
    return id
}

export function coreCloseSync(handles,id){
    const object=handles.get(id)
    if(!object || object.syncName===undefined)return false
    object.refs--
    return handles.delete(id)
}

// GetFileSize returns the low DWORD, GetFileSizeEx writes a LARGE_INTEGER.
export function coreFileSize(file,out,extended,view,error){
    const failed=extended?0:0xffffffff
    if(!file?.f){error(6);return failed}
    const size=file.f.size
    if(!Number.isSafeInteger(size)||size<0){error(534);return failed}
    if(extended&&!out){error(87);return failed}
    if(out && (out<0||out+(extended?8:4)>view.byteLength)){error(998);return failed}
    if(extended){
        view.setBigUint64(out,BigInt(size),true)
        return 1
    }
    if(out)view.setUint32(out,Math.floor(size/4294967296),true)
    const low=size>>>0
    if(low===0xffffffff)error(0)
    return low
}

// SetEndOfFile uses the current offset and never moves the file pointer.
// GENERIC_WRITE, GENERIC_ALL and FILE_WRITE_DATA grant resize access.
export function coreSetEndOfFile(file,fs,error){
    const fail=code=>{error(code);return 0}
    if(!file?.f)return fail(6)
    if(!(file.access&0x50000002))return fail(5)
    if(!Number.isSafeInteger(file.pos))return fail(87)
    if(file.pos<0)return fail(131)
    try{
        fs.truncate(file)
    }catch(e){
        if(!Number.isInteger(e?.win32Error)||e.win32Error<=0)throw e
        return fail(e.win32Error)
    }
    return 1
}

// Synchronous guest I/O. The mount owns the file position and storage limits.
// Map only explicit host errors. Unexpected backend failures must stay visible.
// Overlay I/O completes inline. Keep the result in the guest OVERLAPPED so
// callers can query multiple independent offsets without a host-side cache.
export function coreOverlappedResult(file,request,out,wait,view,error){
    const fail=code=>{error(code);return 0}
    if(!file?.f||file.stream)return fail(6)
    if(!coreGuestRange(view,request,20)||!coreGuestRange(view,out,4))return fail(998)
    const status=view.getUint32(request,true)
    // This provider never queues work. A foreign pending request cannot be
    // waited on by spinning the browser thread.
    if(status===0x103)return fail(wait?50:996)
    const bytes=view.getUint32(request+4,true)
    view.setUint32(out,bytes,true)
    if(status===0xc0000011)return fail(38)
    return status===0?1:fail(87)
}

export function coreTransfer(file,buffer,count,out,overlapped,write,context){
    const {view,error,handles,notify}=context
    const fail=code=>{error(code);return 0}
    if(out){
        if(out<0||out+4>view.byteLength)return fail(998)
        view.setUint32(out,0,true)
    }
    if(!file?.f)return fail(6)
    if(file.overlapped&&!overlapped)return fail(87)
    if(overlapped){
        if(!file.overlapped)return fail(50)
        if(!coreGuestRange(view,overlapped,20))return fail(998)
        const low=view.getUint32(overlapped+8,true),high=view.getUint32(overlapped+12,true)
        const eventId=view.getUint32(overlapped+16,true)
        const event=eventId?handles.get(eventId):null
        if(eventId&&event?.kind!=='CreateEventA')return fail(6)
        const append=write&&high===0xffffffff&&low===0xffffffff
        if(!append&&high>0x1fffff)return fail(87)
        const prior=file.pos
        file.pos=append?file.f.size:high*0x100000000+low
        view.setUint32(overlapped,0xc000000d,true) // invalidate an earlier completion
        view.setUint32(overlapped+4,0,true)
        try{
            if(!coreDiskTransfer(file,buffer,count,overlapped+4,write,context))return 0
        }finally{file.pos=prior}
        const bytes=view.getUint32(overlapped+4,true)
        const eof=!write&&count>0&&!bytes
        view.setUint32(overlapped,eof?0xc0000011:0,true)
        if(out)view.setUint32(out,bytes,true)
        if(event){event.signaled=true;notify(event)}
        return eof?fail(38):1
    }
    return coreDiskTransfer(file,buffer,count,out,write,context)
}

function coreDiskTransfer(file,buffer,count,out,write,{fs,guest,view,error}){
    const fail=code=>{error(code);return 0}
    if(file.access!==undefined&&!(file.access&(write?0x50000006:0x90000001)))return fail(5)
    if(count&&(!buffer||buffer<0||buffer+count>guest.byteLength))return fail(998)
    if(!count)return 1
    let transferred
    try{
        if(write){
            const appendOnly=file.access!==undefined&&!(file.access&0x50000002)&&(file.access&4)
            const prior=file.pos
            if(appendOnly)file.pos=file.f.size
            try{fs.write(file,guest.subarray(buffer,buffer+count))}
            catch(e){file.pos=prior;throw e}
            transferred=count
        }else transferred=fs.readInto(file,count,guest,buffer)
    }catch(e){
        if(!Number.isInteger(e?.win32Error)||e.win32Error<=0)throw e
        return fail(e.win32Error)
    }
    if(!Number.isInteger(transferred)||transferred<0||transferred>count)
        throw Error('invalid synchronous transfer count')
    if(out)view.setUint32(out,transferred,true)
    return 1
}

// One process map also contains HWNDs, registry keys and CRT streams. Each
// close API must refuse other object types before it runs any finalizer.
export function coreCloseHandle(handles,id,api,flush){
    const object=handles.get(id)
    if(!object)return false
    if(api==='FindClose')return Array.isArray(object)&&handles.delete(id)
    if(api==='CloseHandle'){
        if(coreCloseSync(handles,id))return true
        if(object.kind==='thread'||object.kind==='fileMapping'||object.kind==='console'||object.kind==='processToken'||object.process===1)return handles.delete(id)
        if(!object.f||object.stream)return false
    }else if(api!=='fclose'||!object.f||!object.stream)return false
    flush(object)
    return handles.delete(id)
}

// SYSTEMTIME stores eight WORDs. Decode the full input before writing any
// output so overlapping guest buffers do not change a transition decision.
export function coreTime(view,api,a,b,c,error){
    const valid=(p,n)=>Number.isInteger(p)&&p>0&&p+n<=view.byteLength
    const fail=()=>{error(87);return 0}
    const fields=p=>Array.from({length:8},(_,i)=>view.getUint16(p+2*i,true))
    const stamp=([year,month,,day,h,m,s,ms])=>{
        if(year<1601||year>30827||month<1||month>12||!day||day>31||h>23||m>59||s>59||ms>999)
            return NaN
        const value=Date.UTC(year,month-1,day,h,m,s,ms)
        return new Date(value).getUTCDate()===day?value:NaN
    }
    const write=(out,time,local=false)=>{
        if(!valid(out,16)||!Number.isFinite(time))return fail()
        const date=new Date(time)
        const values=['FullYear','Month','Day','Date','Hours','Minutes','Seconds','Milliseconds']
            .map(key=>date['get'+(local?'':'UTC')+key]())
        if(!Number.isFinite(values[0])||values[0]<1601||values[0]>30827)return fail()
        values[1]++
        values.forEach((v,i)=>view.setUint16(out+i*2,v,true))
        return 1
    }
    if(api==='GetSystemTime'||api==='GetLocalTime'){
        write(a,Date.now(),api==='GetLocalTime')
        return 0
    }
    if(api==='FileTimeToSystemTime'){
        if(!valid(a,8))return fail()
        const ticks=view.getBigUint64(a,true)
        if(ticks>=1n<<63n)return fail()
        return write(b,Number(ticks/10000n)-11644473600000)
    }
    if(api==='CompareFileTime'){
        if(!valid(a,8)||!valid(b,8))return fail()
        const x=view.getBigUint64(a,true),y=view.getBigUint64(b,true)
        return x===y?0:x<y?-1:1
    }
    if(api==='SystemTimeToFileTime'){
        if(!valid(a,16)||!valid(b,8))return fail()
        const value=stamp(fields(a))
        if(!Number.isFinite(value))return fail()
        view.setBigUint64(b,coreFileTime(value),true)
        return 1
    }
    if(api!=='SystemTimeToTzSpecificLocalTime'||!valid(b,16))return fail()
    const utc=stamp(fields(b))
    if(!Number.isFinite(utc))return fail()
    if(!a)return write(c,utc,true)
    if(!valid(a,172))return fail()
    const bias=view.getInt32(a,true)
    const standard=fields(a+68),daylight=fields(a+152)
    if(!standard[1]&&!daylight[1])return write(c,utc-bias*60000)
    const winter=bias+view.getInt32(a+84,true),summer=bias+view.getInt32(a+168,true)
    const year=new Date(utc-winter*60000).getUTCFullYear()
    function transition(rule,prior){
        const [absolute,month,weekday,week]=rule
        if(!absolute){
            if(weekday>6||week<1||week>5)return NaN
            const first=new Date(Date.UTC(year,month-1,1)).getUTCDay()
            let day=1+(7+weekday-first)%7+7*(week-1)
            if(day>new Date(Date.UTC(year,month,0)).getUTCDate())day-=7
            rule[0]=year
            rule[3]=day
        }
        return stamp(rule)+prior*60000
    }
    const start=transition(daylight,winter),stop=transition(standard,summer)
    if(!Number.isFinite(start)||!Number.isFinite(stop)||start===stop)return fail()
    const active=start<stop?utc>=start&&utc<stop:utc>=start||utc<stop
    return write(c,utc-(active?summer:winter)*60000)
}

// WIN32_FILE_ATTRIBUTE_DATA has three FILETIMEs and a high/low size pair.
// Preserve unknown timestamps as zero, matching directory enumeration.
export function coreFileAttributes(view,out,level,file,directory,error){
    const fail=code=>{error(code);return 0}
    if(level!==0||!out)return fail(87)
    if(out<0||out+36>view.byteLength)return fail(998)
    if(!directory&&!file)return fail(2)
    const size=directory?0:file.size
    if(!Number.isSafeInteger(size)||size<0)return fail(534)
    const stamp=ms=>Number.isSafeInteger(ms)?coreFileTime(ms):0n
    view.setUint32(out,directory?16:file.readOnly?33:32,true)
    view.setBigUint64(out+4,stamp(file?.created),true)
    view.setBigUint64(out+12,stamp(file?.accessed),true)
    view.setBigUint64(out+20,stamp(file?.modified),true)
    view.setUint32(out+28,Math.floor(size/4294967296),true)
    view.setUint32(out+32,size>>>0,true)
    return 1
}

// Snapshot before clearing. The source (including a BYREF target) may
// point into the destination. Array ownership is not implemented here.
export function coreCopyVariant(guest,dst,src,indirect,{alloc,release,interfaces,allocationSize}){
    const invalid=0x80070057, mismatch=0x80020005, oom=0x8007000e
    const valid=(p,n)=>Number.isInteger(p)&&p>0&&p+n<=guest.length
    if(!valid(dst,16)||!valid(src,16))return invalid
    if(dst===src&&!indirect)return 0
    const view=new DataView(guest.buffer,guest.byteOffset,guest.byteLength)
    let type=view.getUint16(src,true)
    for(let depth=0;indirect&&type===0x400c;depth++){
        src=view.getUint32(src+8,true)
        if(depth>=16||!valid(src,16))return invalid
        type=view.getUint16(src,true)
    }
    const bytes=Uint8Array.from(guest.subarray(src,src+16))
    const copy=new DataView(bytes.buffer)
    const widths=[0,0,2,4,4,8,8,8,4,4,4,2,0,4,0,0,1,1,2,4,8,8,4,4]
    if(type&0x4000){
        if(indirect){
            type&=~0x4000
            const p=copy.getUint32(8,true),n=widths[type]
            if(!n||!valid(p,n))return invalid
            bytes.fill(0)
            copy.setUint16(0,type,true)
            bytes.set(guest.subarray(p,p+n),8)
        }else if(!widths[type&~0x4000]&&type!==0x400c)return mismatch
    }else if(type>1&&!widths[type])return mismatch
    const ptr=copy.getUint32(8,true)
    let undo
    if(type===8&&ptr){
        if(!validBstr(view,ptr,allocationSize))return invalid
        const n=view.getUint32(ptr-4,true)
        const clone=coreAllocBstr(guest,alloc,ptr,n/2)
        if(!clone)return oom
        copy.setUint32(8,clone,true)
        undo=()=>release(clone-4)
    }else if((type===9||type===13)&&ptr){
        if(!interfaces?.has(ptr))return 0x80004002
        interfaces.retain(ptr)
        undo=()=>interfaces.drop(ptr)
    }
    const status=coreClearVariant(guest,dst,release,interfaces,allocationSize)
    if(status){undo?.();return status}
    guest.set(bytes,dst)
    return 0
}

export function coreGuestRange(guest,p,size){
    return Number.isInteger(p)&&p>0&&Number.isInteger(size)&&size>=0&&p<=guest.byteLength-size
}

// Posted messages for one cooperative 32-bit USER thread. The host owns
// routing, input translation and blocking. A null take means "still pending",
// which must never be returned to the guest as GetMessage's WM_QUIT result.
export function coreMessageQueue({getGuest,windowExists,error,limit=10000}){
    const pending=[]
    function post(hwnd,message,wp,lp,time,x,y){
        if(hwnd&&!windowExists(hwnd)){error(1400);return 0}
        if(pending.length>=limit){error(1816);return 0}
        pending.push([hwnd>>>0,message>>>0,wp>>>0,lp>>>0,time>>>0,x|0,y|0])
        return 1
    }
    function receive(out,hwnd,low,high,flags,take){
        const failed=take?-1:0
        if(hwnd&&hwnd!==0xffffffff&&!windowExists(hwnd)){error(1400);return failed}
        if(flags&~3){error(87);return failed}
        const guest=getGuest()
        if(!coreGuestRange(guest,out,28)){error(998);return failed}
        const wanted=hwnd===0xffffffff?0:hwnd
        for(let i=0;i<pending.length;i++){
            const row=pending[i],msg=row[1]
            if(msg!==0x12&&((hwnd&&row[0]!==wanted)||((low||high)&&(msg<low||msg>high))))continue
            const view=new DataView(guest.buffer,guest.byteOffset+out,28)
            for(let j=0;j<7;j++)view.setUint32(4*j,row[j],true)
            if(flags&1)pending.splice(i,1)
            return take&&msg===0x12?0:1
        }
        return take?null:0
    }
    return {post,
        peek:(out,hwnd,low,high,flags)=>receive(out,hwnd,low,high,flags,false),
        take:(out,hwnd,low,high)=>receive(out,hwnd,low,high,1,true),
        get size(){return pending.length}
    }
}

// USER32 RECT values contain signed LONGs, often unaligned in packed game
// objects. Read both sources before writing an aliased destination.
export function coreRects(getGuest){
    let guest,view
    function valid(ptr){
        const bytes=getGuest()
        if(bytes!==guest){
            guest=bytes
            view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength)
        }
        return coreGuestRange(guest,ptr,16)
    }
    const read=p=>view.getInt32(p,true)
    function write(p,l,t,r,b){
        view.setInt32(p,l,true)
        view.setInt32(p+4,t,true)
        view.setInt32(p+8,r,true)
        view.setInt32(p+12,b,true)
        return 1
    }
    const empty=(l,t,r,b)=>l>=r||t>=b
    function combine(out,a,b,union){
        if(!valid(out)||!valid(a)||!valid(b))return 0
        const l=read(a),t=read(a+4),r=read(a+8),bottom=read(a+12)
        const x=read(b),y=read(b+4),u=read(b+8),v=read(b+12)
        if(union){
            if(!empty(l,t,r,bottom)){
                if(empty(x,y,u,v))return write(out,l,t,r,bottom)
                return write(out,Math.min(l,x),Math.min(t,y),Math.max(r,u),Math.max(bottom,v))
            }
            if(!empty(x,y,u,v))return write(out,x,y,u,v)
        }else{
            const left=Math.max(l,x),top=Math.max(t,y),right=Math.min(r,u),end=Math.min(bottom,v)
            if(!empty(left,top,right,end))return write(out,left,top,right,end)
        }
        write(out,0,0,0,0)
        return 0
    }
    return {
        SetRect:(p,l,t,r,b)=>valid(p)?write(p,l,t,r,b):0,
        SetRectEmpty:p=>valid(p)?write(p,0,0,0,0):0,
        CopyRect(out,src){
            if(!valid(out)||!valid(src))return 0
            return write(out,read(src),read(src+4),read(src+8),read(src+12))
        },
        IsRectEmpty:p=>+(!valid(p)||empty(read(p),read(p+4),read(p+8),read(p+12))),
        PtInRect(p,x,y){
            x|=0
            y|=0
            return +(valid(p)&&x>=read(p)&&y>=read(p+4)&&x<read(p+8)&&y<read(p+12))
        },
        OffsetRect(p,x,y){
            if(!valid(p))return 0
            return write(p,read(p)+x,read(p+4)+y,read(p+8)+x,read(p+12)+y)
        },
        IntersectRect:(out,a,b)=>combine(out,a,b,false),
        UnionRect:(out,a,b)=>combine(out,a,b,true)
    }
}

// StringFromGUID2 counts UTF-16 units including the terminator.
export function coreGuidString(guest,src,out,capacity){
    if((capacity|0)<39||!coreGuestRange(guest,src,16)||!coreGuestRange(guest,out,78))return 0
    const order=[3,2,1,0,5,4,7,6,8,9,10,11,12,13,14,15]
    const digits=order.map(i=>guest[src+i].toString(16).padStart(2,'0')).join('').toUpperCase()
    const id='{'+digits.replace(/^(........)(....)(....)(....)(.*)$/,'$1-$2-$3-$4-$5')+'}\0'
    for(let i=0;i<id.length;i++){
        guest[out+2*i]=id.charCodeAt(i)
        guest[out+2*i+1]=0
    }
    return id.length
}

// WIN32_FIND_DATAA/W on x86. Do not consume an entry on a failed copy.
export function coreFindData(view,out,wide,{name,attr,size,modified}){
    const length=wide?592:320
    if(!coreGuestRange(view,out,length))return 998
    const encoded=wide?null:new TextEncoder().encode(name)
    if((wide?name.length:encoded.length)>=260)return 206
    if(!Number.isSafeInteger(size)||size<0)return 87
    const record=new Uint8Array(view.buffer,view.byteOffset+out,length)
    record.fill(0)
    view.setUint32(out,attr,true)
    if(Number.isSafeInteger(modified))view.setBigUint64(out+20,coreFileTime(modified),true)
    view.setUint32(out+28,Math.floor(size/4294967296),true)
    view.setUint32(out+32,size,true)
    if(wide){
        for(let i=0;i<name.length;i++)view.setUint16(out+44+i*2,name.charCodeAt(i),true)
    }else record.set(encoded,44)
    return 0
}

// Directory and full path queries count bytes (A) or UTF-16 units (W).
export function corePathResult(view,path,out,capacity,wide,part,error){
    const encoded=wide?null:new TextEncoder().encode(path)
    const n=wide?path.length:encoded.length,unit=wide?2:1
    if(capacity<=n)return n+1
    if(!coreGuestRange(view,out,(n+1)*unit)||part&&!coreGuestRange(view,part,4)){
        error(998);return 0
    }
    if(wide){
        for(let i=0;i<n;i++)view.setUint16(out+2*i,path.charCodeAt(i),true)
        view.setUint16(out+2*n,0,true)
    }else{
        new Uint8Array(view.buffer,view.byteOffset+out,n).set(encoded)
        view.setUint8(out+n,0)
    }
    if(part){
        const start=wide?Math.max(path.lastIndexOf('/'),path.lastIndexOf('\\'))+1:
            Math.max(encoded.lastIndexOf(47),encoded.lastIndexOf(92))+1
        view.setUint32(part,start===n?0:out+start*unit,true)
    }
    return n
}

// A single stereo speaker destination, scoped to one guest audio context.
// MIXERCONTROL is 148 bytes on i686, including both six-DWORD unions.
export function corePlaybackMixer(guest,send){
    const view=new DataView(guest.buffer,guest.byteOffset,guest.byteLength)
    const get=p=>view.getUint32(p,true),put=(p,v)=>view.setUint32(p,v,true)
    const valid=(p,n)=>coreGuestRange(guest,p,n)
    const handles=new Set(),line=0x1000
    const controls=[{id:1,type:0x50030001,name:'Volume',max:65535},{id:2,type:0x20010002,name:'Mute',max:1}]
    let serial=0,volume=65535,mute=0
    function reset(){
        handles.clear()
        volume=65535;mute=0
    }
    function name(p,text){
        for(let i=0;i<text.length;i++)guest[p+i]=text.charCodeAt(i)
    }
    function control(p,c){
        guest.fill(0,p,p+148)
        put(p,148);put(p+4,c.id);put(p+8,c.type);put(p+12,1)
        name(p+20,c.name);name(p+36,c.name)
        put(p+104,c.max);put(p+124,c.max+1)
    }
    function invoke(api,object,p,flags,active){
        if(api==='mixerClose')return handles.delete(object)?0:5
        if(!active)return coreMixerUnavailable(api,guest,object,p,flags)
        if(api==='mixerGetDevCapsA'){
            if(object&&!handles.has(object))return 2
            const size=Math.min(48,flags)
            if(!size)return 0
            if(!valid(p,size))return 11
            const caps=new Uint8Array(48)
            caps[5]=1;caps[44]=1
            caps.set(new TextEncoder().encode('Web Audio'),8)
            guest.set(caps.subarray(0,size),p)
            return 0
        }
        const query=flags&0x0fffffff
        if(flags&0x70000000)return 10
        if(flags&0x80000000){
            if(!handles.has(object))return 5
        }else if(object)return 2
        if(api==='mixerOpen'){
            if(query)return 10 // No callback delivery.
            if(!valid(p,4))return 11
            if(serial===0xffffff)return 7
            const id=0x4d000000+(++serial)
            handles.add(id);put(p,id)
            return 0
        }
        const size=api==='mixerGetLineInfoA'?168:24
        if(!valid(p,size)||get(p)!==size)return 11
        if(api==='mixerGetLineInfoA'){
            if(query>4)return 10
            if(query===1||query===0&&get(p+4)!==0||query===2&&get(p+12)!==line||
               query===3&&get(p+24)!==4||query===4&&get(p+120)!==1)return 1024
            guest.fill(0,p,p+168)
            put(p,168);put(p+8,0xffffffff);put(p+12,line);put(p+16,1)
            put(p+24,4);put(p+28,2);put(p+36,2)
            name(p+40,'Speakers');name(p+56,'Web Audio Speakers')
            put(p+120,1);put(p+132,0x100);name(p+136,'Web Audio')
            return 0
        }
        const out=get(p+20)
        if(api==='mixerGetLineControlsA'){
            if(query>2)return 10
            if(query!==1&&get(p+4)!==line)return 1024
            const key=get(p+8)
            const found=query?controls.filter(c=>(query===1?c.id:c.type)===key):controls
            if(!found.length)return 1025
            if(get(p+12)!==found.length||get(p+16)!==148||!valid(out,148*found.length))return 11
            put(p+4,line)
            found.forEach((c,i)=>control(out+148*i,c))
            return 0
        }
        if(query)return 10
        const id=get(p+4)
        if(id!==1&&id!==2)return 1025
        if(get(p+8)!==1||get(p+12)||get(p+16)!==4||!valid(out,4))return 11
        if(api==='mixerGetControlDetailsA'){
            put(out,id===1?volume:mute)
            return 0
        }
        if(api!=='mixerSetControlDetails')return 8
        const value=get(out)
        if(value>controls[id-1].max)return 1026
        if(id===1)volume=value
        else mute=value
        send({op:'mixer',gain:mute?0:volume/65535})
        return 0
    }
    return {invoke,reset}
}

// Preserve the no-driver path until the guest selects an audio context.
export function coreMixerUnavailable(api,guest,object,output,flags){
    if(api==='mixerClose')return 5
    if(api==='mixerGetDevCapsA'){
        if(flags&&!coreGuestRange(guest,output,Math.min(flags,48)))return 11
        return 2
    }
    const kind=(flags>>>28)&7,handle=!!(flags&0x80000000)
    if(kind>5||kind===5&&handle)return 10
    if(api==='mixerOpen'){
        const mode=flags&0x0fffffff
        if(mode!==0&&mode!==0x10000)return 10
        if(output&&!coreGuestRange(guest,output,4))return 11
    }else{
        const query=flags&0x0fffffff
        const max=api==='mixerGetLineInfoA'?4:api==='mixerGetLineControlsA'?2:1
        if(query>max)return 10
        if(!coreGuestRange(guest,output,4))return 11
    }
    if(handle)return 5
    return object===0&&api==='mixerOpen'?6:2
}

// Packed Win32 SHFILEOPSTRUCTW. Only a single explicit file per side.
// Parse both MULTI_SZ strings before touching the virtual filesystem.
export function coreShellFile(view,p,read,change){
    if(!coreGuestRange(view,p,30))return 87
    const get=i=>view.getUint32(p+i,true)
    const op=get(4),flags=view.getUint16(p+16,true)
    view.setUint32(p+18,0,true)
    if(op<1||op>4)return 87
    if(flags&~0x614)return 50
    function single(ptr){
        if(!ptr)return ''
        const path=read(ptr)
        return view.getUint16(ptr+path.length*2+2,true)===0?path:''
    }
    let source,target
    try{
        source=single(get(8))
        if(op!==3)target=single(get(12))
    }catch{return 998}
    if(!source||op!==3&&!target)return 87
    return change(op===3?'delete':op===2?'copy':'move',source,target,1)
}

// Operate on a guest volume only. The adapter commits after every path,
// sharing and destination check has succeeded.
export function coreFileChange(op,source,target,exclusive,{stat,dir,locked,commit}){
    if(!['delete','move','copy'].includes(op))return 87
    const remove=op==='delete',copy=op==='copy'
    for(const path of remove?[source]:[source,target]){
        if(!path)return 2
        if(/[<>:"|?*\x00-\x1f]/.test(path.replace(/^[a-z]:/i,'')))return 123
        if(dir(path))return 5
        if(path.endsWith('/')||!dir(path.slice(0,path.lastIndexOf('/'))+'/'))return 3
    }
    const file=stat(source)
    if(!file)return 2
    if(locked(file,copy))return 32
    if(!remove){
        const existing=stat(target)
        if(existing){
            if(copy&&exclusive)return 80
            if(!copy&&existing!==file)return 183
            if(copy&&existing===file)return 32
            if(locked(existing,false))return 32
        }
    }
    return commit(op,source,target)
}

// One aligned little-endian x86 LONG within the guest's slice of Wasm memory.
// The JS host uses native little-endian typed arrays for the guest registers too.
export function coreInterlocked(guest,api,p,value,comparand){
    if(!coreGuestRange(guest,p,4)||p%4)throw new RangeError(api+' invalid LONG')
    const word=new Uint32Array(guest.buffer,guest.byteOffset+p,1)
    switch(api){
        case 'InterlockedIncrement':return (Atomics.add(word,0,1)+1)>>>0
        case 'InterlockedDecrement':return (Atomics.sub(word,0,1)-1)>>>0
        case 'InterlockedCompareExchange':return Atomics.compareExchange(word,0,comparand,value)
        case 'InterlockedExchange':return Atomics.exchange(word,0,value)
        case 'InterlockedExchangeAdd':return Atomics.add(word,0,value)
        default:throw new TypeError('unknown interlocked operation '+api)
    }
}

// Code pages used by the guest's ANSI and OEM defaults. Undefined CP1252
// bytes keep their C1 control values. Use explicit tables in Node and browsers.
const coreSingleBytePages={
    850:"ÇüéâäàåçêëèïîìÄÅÉæÆôöòûùÿÖÜø£Ø×ƒáíóúñÑªº¿®¬½¼¡«»░▒▓│┤ÁÂÀ©╣║╗╝¢¥┐└┴┬├─┼ãÃ╚╔╩╦╠═╬¤ðÐÊËÈıÍÎÏ┘┌█▄¦Ì▀ÓßÔÒõÕµþÞÚÛÙýÝ¯´\u00ad±‗¾¶§÷¸°¨·¹³²■\u00a0",
    1252:"€\u0081‚ƒ„…†‡ˆ‰Š‹Œ\u008dŽ\u008f\u0090‘’“”•–—˜™š›œ\u009džŸ\u00a0¡¢£¤¥¦§¨©ª«¬\u00ad®¯°±²³´µ¶·¸¹º»¼½¾¿ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖ×ØÙÚÛÜÝÞßàáâãäåæçèéêëìíîïðñòóôõö÷øùúûüýþÿ",
    437:"ÇüéâäàåçêëèïîìÄÅÉæÆôöòûùÿÖÜ¢£¥₧ƒáíóúñÑªº¿⌐¬½¼¡«»░▒▓│┤╡╢╖╕╣║╗╝╜╛┐└┴┬├─┼╞╟╚╔╩╦╠═╬╧╨╤╥╙╘╒╓╫╪┘┌█▄▌▐▀αßΓπΣσµτΦΘΩδ∞φε∩≡±≥≤⌠⌡÷≈°∙·√ⁿ²■\u00a0",
}
// Return the high half used by coreCrtLocale and coreConvertText. Strings
// are immutable, callers cannot alter the process's byte mapping.
export function coreSingleBytePage(page){
    return coreSingleBytePages[page]??null
}
export function coreConvertText(view,toBytes,page,flags,src,count,out,capacity,fallback,used,error){
    const fail=code=>{error(code);return 0}
    const unit=toBytes?2:1,utf8=page===65001
    const ansi=page===0
    if(ansi||page===3)page=1252
    if(page===1)page=437
    const table=coreSingleBytePages[page]
    if(!utf8 && !table)return fail(87)
    if(utf8 && (fallback||used))return fail(87)
    const composite=toBytes&&!utf8&&(flags&0x200)
    // WC_COMPOSITECHECK, with either implicit or explicit WC_SEPCHARS.
    // Reject the other fallback modes until they are implemented.
    const allowed=utf8?(toBytes?0x80:8):(toBytes?(composite?0x620:0x400):9)
    if(flags&~allowed)return fail(1004)
    count|=0
    if(!src||!count||count< -1||(capacity|0)<0||src===out||(!out&&capacity))return fail(87)
    if((used&&!coreGuestRange(view,used,4))||(fallback&&!coreGuestRange(view,fallback,1)))return fail(998)
    if(count===-1){
        count=0
        for(let at=src;;at+=unit){
            if(!coreGuestRange(view,at,unit))return fail(998)
            count++
            if(!(toBytes?view.getUint16(at,true):view.getUint8(at)))break
        }
    }
    if(!coreGuestRange(view,src,count*unit))return fail(998)
    // XP preserves the ANSI prefix on a short default WideCharToMultiByte call.
    let result,substituted=false
    if(toBytes){
        if(utf8){
            let text=''
            for(let i=0;i<count;i++)text+=String.fromCharCode(view.getUint16(src+2*i,true))
            if(flags&0x80){
                for(const ch of text){
                    const cp=ch.codePointAt(0)
                    if(cp>=0xd800&&cp<=0xdfff)return fail(1113)
                }
            }
            result=new TextEncoder().encode(text)
        }else{
            result=new Uint8Array(count)
            const replacement=fallback?view.getUint8(fallback):63
            let written=0
            for(let i=0;i<count;i++){
                const cp=view.getUint16(src+2*i,true)
                // Only consume the mark if a composed byte exists in this
                // page. Otherwise convert each unit with the normal fallback.
                if(composite&&i+1<count){
                    const next=view.getUint16(src+2*i+2,true)
                    if(next>=0x300&&next<=0x36f){
                        const pair=String.fromCharCode(cp,next).normalize('NFC')
                        const index=pair.length===1?table.indexOf(pair):-1
                        if(index>=0){result[written++]=128+index;i++;continue}
                    }
                }
                if(cp<128){result[written++]=cp;continue}
                const index=table.indexOf(String.fromCharCode(cp))
                if(index<0){substituted=true;result[written++]=replacement}
                else result[written++]=128+index
            }
            if(written<count)result=result.subarray(0,written)
        }
    }else if(utf8){
        // Copy shared Wasm bytes before passing them to TextDecoder.
        const bytes=new Uint8Array(view.buffer,view.byteOffset+src,count).slice()
        try{result=new TextDecoder('utf-8',{fatal:!!(flags&8),ignoreBOM:true}).decode(bytes)}
        catch(e){if(e instanceof TypeError)return fail(1113);throw e}
    }else{
        result=''
        for(let i=0;i<count;i++){
            const v=view.getUint8(src+i)
            result+=v<128?String.fromCharCode(v):table[v-128]
        }
    }
    if(capacity){
        if(capacity<result.length){
            if(toBytes&&ansi&&!flags&&!fallback&&!used){
                if(!coreGuestRange(view,out,capacity))return fail(998)
                new Uint8Array(view.buffer,view.byteOffset+out,capacity).set(result.subarray(0,capacity))
            }
            return fail(122)
        }
        if(!coreGuestRange(view,out,result.length*(toBytes?1:2)))return fail(998)
        if(toBytes)new Uint8Array(view.buffer,view.byteOffset+out,result.length).set(result)
        else for(let i=0;i<result.length;i++)view.setUint16(out+2*i,result.charCodeAt(i),true)
    }
    if(used)view.setUint32(used,+substituted,true)
    return result.length
}

// Guest memory DCs only. Keep plain records in the process handle table so
// save/restore preserves object selections without serializing JS closures.
export function coreGdi(guest,handles,next,alloc,release){
    const view=new DataView(guest.buffer,guest.byteOffset,guest.length)
    const span=(p,n)=>coreGuestRange(guest,p,n)
    const put=(p,x)=>view.setUint32(p,x,true)
    const brush=2,font=6,bitmap=7
    function create(record){
        const h=next()
        handles.set(h,record)
        return h
    }
    function stock(type){
        for(const [h,item] of handles)if(item?.kind==='gdi'&&item.type===type&&item.stock)return h
        const record=type===brush?{color:0xffffff}:type===font?{header:new Uint8Array(28),face:'System'}:
            {width:1,height:1,stride:2,bpp:1,bits:0}
        return create({kind:'gdi',type,stock:true,...record})
    }
    const dc=h=>handles.get(h)?.kind==='memoryDC'?handles.get(h):null
    const object=h=>handles.get(h)?.kind==='gdi'?handles.get(h):null
    function selected(h){
        const type=object(h).type
        for(const item of handles.values())if(item?.kind==='memoryDC'&&item.selected[type]===h)return true
        return false
    }
    function section(h,info,usage,out,file,offset){
        if((h&&!dc(h))||usage||file||offset||!span(info,40)||!span(out,4))return 0
        const width=view.getInt32(info+4,true),height=view.getInt32(info+8,true)
        const bpp=view.getUint16(info+14,true)
        if(view.getUint32(info,true)!==40||width<=0||!height||view.getUint16(info+12,true)!==1||
           ![24,32].includes(bpp)||view.getUint32(info+16,true))return 0
        const stride=Math.ceil(width*bpp/32)*4,size=stride*Math.abs(height)
        if(!Number.isSafeInteger(size)||size+4095>guest.length)return 0
        let base
        try{base=alloc(size+4095)}catch(e){
            if(!e.message?.startsWith('heap exhausted '))throw e
            return 0
        }
        if(!base)return 0
        const bits=Math.ceil(base/4096)*4096
        if(!span(bits,size)){release(base);return 0}
        guest.fill(0,bits,bits+size)
        put(out,bits)
        return create({kind:'gdi',type:bitmap,width,height,stride,bpp,size,base,bits})
    }
    function createFont(p,wide){
        if(!span(p,wide?92:60))return 0
        let face=''
        for(let i=0;i<32;i++){
            const v=wide?view.getUint16(p+28+2*i,true):guest[p+28+i]
            if(!v)break
            face+=!wide&&v>=128?coreSingleBytePages[1252][v-128]:String.fromCharCode(v)
        }
        return create({kind:'gdi',type:font,header:guest.slice(p,p+28),face})
    }
    // Printable ASCII, five bits per row. One horizontal and one vertical
    // spacing pixel complete a 6x8 cell. Missing characters use '?'.
    const rows=[
        '0000000','4444404','aa00000','aavava0','4fke5u4','oh248h3','cik8laq','4400000',
        '2488842','8422248','0alela0','004v400','0000048','000v000','0000004','112448g',
        'ehjlphe','4c4444e','eh1248v','u11e11u','26aiv22','vggu11u','68guhhe','v124888',
        'ehhehhe','ehhf12c','0040040','0040048','1248421','00v0v00','g84248g','eh12404',
        'ehlnlge','ehhvhhh','uhhuhhu','fgggggf','uhhhhhu','vgguggv','vgguggg','fggnhhf',
        'hhhvhhh','e44444e','72222ic','hikokih','ggggggv','hrllhhh','hppljjh','ehhhhhe',
        'uhhuggg','ehhhlid','uhhukhh','fgge11u','v444444','hhhhhhe','hhhhha4','hhhllla',
        'hha4ahh','hha4444','v1248gv','e88888e','gg84421','e22222e','4ah0000','000000v',
        '8400000','00e1fhf','gguhhhu','00fgggf','11fhhhf','00ehvge','349e888','00fhf1e',
        'gguhhhh','40c444e','206222c','ggiokih','c44444e','00qlllh','00uhhhh','00ehhhe',
        '00uhhug','00fhhf1','00mpggg','00fge1u','88u8896','00hhhhf','00hhha4','00hhlla',
        '00ha4ah','00hhf1e','00v248v','3488443','4444444','o42244o','009m000'
    ]
    function layout(h){
        const target=dc(h)
        if(!target||target.mapMode!==1)return null
        const {header}=object(target.selected[font])
        const log=new DataView(header.buffer,header.byteOffset,header.byteLength)
        const height=Math.abs(log.getInt32(0,true))||16
        const width=Math.abs(log.getInt32(4,true))||Math.max(1,Math.round(height*0.75))
        if(height>512||width>512||log.getInt32(8,true)||log.getInt32(12,true))return null
        const ascent=Math.max(1,Math.round(height*7/8))
        return {target,header,height,width,ascent,ink:Math.max(1,Math.round(width*5/6))}
    }
    const glyph=ch=>ch>=32&&ch<=126?ch:63
    function inkAt(shape,ch,x,y){
        const row=rows[glyph(ch)-32][Math.floor(y*7/shape.ascent)]
        return (parseInt(row,32)>>(4-Math.floor(x*5/shape.ink)))&1
    }
    function metrics(h,out,wide){
        const shape=layout(h),size=wide?60:56
        if(!shape||!span(out,size))return 0
        const {height,width,ascent,header}=shape
        const weight=new DataView(header.buffer,header.byteOffset).getInt32(16,true)||400
        guest.fill(0,out,out+size)
        ;[height,ascent,height-ascent,0,0,width,width,weight,0,96,96].forEach((v,i)=>put(out+i*4,v))
        const unit=wide?2:1
        ;[32,126,63,32].forEach((v,i)=>guest[out+44+unit*i]=v)
        guest.set([header[20],header[21],header[22],header[27]&0xf0,header[23]],out+44+4*unit)
        return 1
    }
    function outline(h,ch,format,gm,size,buf,mat){
        const shape=layout(h),mode=format&~0x80,fail=0xffffffff
        if(!shape||!span(gm,20)||!span(mat,16)||![0,1,4,5,6].includes(mode))return fail
        for(let i=0;i<4;i++)if(view.getUint32(mat+4*i,true)!==(i%3===0?65536:0))return fail
        const {width,ascent,ink}=shape
        const stride=Math.ceil((mode===1?ink/8:ink)/4)*4
        const count=ch===32||!mode?0:stride*ascent
        if(count&&buf&&size&&(size<count||!span(buf,count)))return fail
        put(gm,ch===32?0:ink);put(gm+4,ch===32?0:ascent)
        put(gm+8,0);put(gm+12,ch===32?0:ascent);put(gm+16,width)
        if(!count||!buf||!size)return count
        guest.fill(0,buf,buf+count)
        for(let y=0;y<ascent;y++)for(let x=0;x<ink;x++){
            if(!inkAt(shape,ch,x,y))continue
            const p=buf+y*stride
            if(mode===1)guest[p+(x>>3)]|=128>>(x&7)
            else guest[p+x]=1<<(2*(mode-3))
        }
        return count
    }
    function placement(h,src,count,max,result,flags,wide){
        const shape=layout(h),unit=wide?2:1
        if(!shape||!count||count>65535||!span(src,count*unit)||(flags&~0x100000))return 0
        const {width,height}=shape
        const fit=flags&0x100000?Math.min(count,Math.floor(max/width)):count
        if(fit*width>65535)return 0
        if(result){
            if(!span(result,36)||view.getUint32(result,true)!==36)return 0
            const capacity=view.getUint32(result+28,true),n=Math.min(fit,capacity)
            const ptrs=Array.from({length:6},(_,i)=>view.getUint32(result+4+i*4,true))
            if(ptrs.some((p,i)=>p&&!span(p,n*[unit,4,4,4,1,2][i])))return 0
            const [text,order,dx,caret,classes,glyphs]=ptrs
            const input=guest.slice(src,src+n*unit)
            if(text)guest.set(input,text)
            for(let i=0;i<n;i++){
                const ch=wide?input[i*2]|input[i*2+1]<<8:input[i]
                if(order)put(order+4*i,i)
                if(dx)put(dx+4*i,width)
                if(caret)put(caret+4*i,i*width)
                if(classes)guest[classes+i]=ch>=48&&ch<=57?5:(ch>=65&&ch<=90)||(ch>=97&&ch<=122)?1:3
                if(glyphs)view.setUint16(glyphs+2*i,glyph(ch),true)
            }
            put(result+28,n);put(result+32,fit)
        }
        return height*65536+fit*width
    }
    function drawText(h,x,y,flags,rect,src,count,dx,wide){
        const shape=layout(h),unit=(wide||(flags&16))?2:1
        if(!shape||(flags&~0x1016)||count>8192||(count&&!span(src,count*unit))||
            (dx&&count&&!span(dx,count*4))||(flags&6&&!span(rect,16)))return 0
        const {target,width,height,ink,ascent}=shape
        const dib=object(target.selected[bitmap]),align=target.alignment
        if(!dib?.bits||(align&0x100))return 0
        const {bits,stride,bpp}=dib,lines=Math.abs(dib.height),bytes=bpp/8
        let left=0,right=dib.width,top=0,bottom=lines
        function pixel(col,row,color){
            const off=bits+(dib.height<0?row:lines-1-row)*stride+col*bytes
            guest[off]=color>>16;guest[off+1]=color>>8;guest[off+2]=color
            if(bytes===4)guest[off+3]=0
        }
        function fill(l,t,r,b){
            for(let j=Math.max(t,top);j<Math.min(b,bottom);j++)
                for(let i=Math.max(l,left);i<Math.min(r,right);i++)pixel(i,j,target.background)
        }
        const chars=Array.from({length:count},(_,i)=>unit===2?view.getUint16(src+i*2,true):guest[src+i])
        const advance=chars.map((_,i)=>dx?view.getInt32(dx+4*i,true):width)
        const length=advance.reduce((sum,n)=>sum+n,0)
        if(align&1){x=target.x;y=target.y}
        x|=0;y|=0
        if(flags&6){
            const [l,t,r,b]=[0,4,8,12].map(i=>view.getInt32(rect+i,true))
            if(flags&2)fill(l,t,r,b)
            if(flags&4){
                left=Math.max(left,l);right=Math.min(right,r)
                top=Math.max(top,t);bottom=Math.min(bottom,b)
            }
        }
        if(align&1)target.x=(x+length)>>>0
        if((align&6)===6)x-=Math.floor(length/2)
        else if(align&2)x-=length
        if((align&24)===24)y-=ascent
        else if(align&8)y-=height
        if(target.backgroundMode===2&&count)fill(Math.min(x,x+length),y,Math.max(x,x+length),y+height)
        for(let i=0;i<count;i++){
            if(i)x+=advance[i-1]
            if(chars[i]===32||x>=right||x+ink<=left)continue
            for(let j=Math.max(0,top-y);j<Math.min(ascent,bottom-y);j++)
                for(let k=Math.max(0,left-x);k<Math.min(ink,right-x);k++)
                    if(inkAt(shape,chars[i],k,j))pixel(x+k,y+j,target.text)
        }
        return 1
    }
    function describe(h,n,p,wide){
        const item=object(h)
        if(!item)return 0
        const full=item.type===brush?12:item.type===font?(wide?92:60):item.stock?24:84
        if(!p)return full
        const size=item.type===bitmap&&n<84?24:full
        if((n|0)<size||!span(p,size))return 0
        guest.fill(0,p,p+size)
        if(item.type===brush)put(p+4,item.color)
        else if(item.type===font){
            guest.set(item.header,p)
            for(let i=0;i<item.face.length;i++){
                const ch=item.face.charCodeAt(i)
                if(wide)view.setUint16(p+28+i*2,ch,true)
                else{
                    const index=coreSingleBytePages[1252].indexOf(item.face[i])
                    guest[p+28+i]=ch<128?ch:index<0?63:index+128
                }
            }
        }else{
            const {width,height,stride,bpp,bits}=item
            put(p+4,width);put(p+8,Math.abs(height));put(p+12,stride)
            put(p+16,1|(bpp<<16));put(p+20,bits)
            if(size===84){
                put(p+24,40);put(p+28,width);put(p+32,height)
                put(p+36,1|(bpp<<16));put(p+44,item.size)
            }
        }
        return size
    }
    function select(h,value){
        const target=dc(h),item=object(value)
        if(!target||!item)return 0
        const old=target.selected[item.type]
        if(old!==value&&item.type===bitmap&&!item.stock&&selected(value))return 0
        target.selected[item.type]=value
        return old
    }
    function remove(h){
        const item=object(h)
        if(!item)return 0
        if(item.stock)return 1
        if(selected(h))return 0
        handles.delete(h)
        if(item.base)release(item.base)
        return 1
    }
    function change(h,field,value){
        const target=dc(h)
        if(!target)return field==='backgroundMode'||field==='mapMode'?0:0xffffffff
        if(field==='backgroundMode'&&value!==1&&value!==2)return 0
        if(field==='mapMode'&&(value<1||value>8))return 0
        if(field==='alignment'&&((value&~0x11f)||(value&6)===4||(value&24)===16))return 0xffffffff
        const old=target[field]
        target[field]=value
        return old
    }
    return {
        brush:color=>create({kind:'gdi',type:brush,color}),
        createDC:h=>h&&!dc(h)?0:create({kind:'memoryDC',selected:{
            [brush]:stock(brush),[font]:stock(font),[bitmap]:stock(bitmap)},
            text:0,background:0xffffff,backgroundMode:2,mapMode:1,alignment:0,x:0,y:0}),
        deleteDC:h=>dc(h)?+handles.delete(h):0,
        current:(h,type)=>dc(h)?.selected[type]??0,
        move(h,x,y,out){
            const target=dc(h)
            if(!target||(out&&!span(out,8)))return 0
            if(out){put(out,target.x);put(out+4,target.y)}
            target.x=x;target.y=y
            return 1
        },
        write(h,n,p){
            const item=object(h)
            if(item?.type!==bitmap||!item.bits||(n|0)<=0)return 0
            const size=Math.min(n,item.size)
            if(!span(p,size))return 0
            guest.copyWithin(item.bits,p,p+size)
            return size
        },
        // This raster font has neither shaping tables nor scalable outlines.
        language:h=>dc(h)?0:0xffffffff,
        outlineMetrics(h,size,out,error){
            if(!dc(h))error(6)
            else if(out&&size&&!span(out,size))error(998)
            return 0
        },
        section,createFont,describe,select,remove,change,metrics,placement,outline,drawText
    }
}

// Read only terminated guest strings. A paths follow the guest UTF-8 convention.
export function coreGuestString(guest,p,wide=false){
    const unit=wide?2:1
    if(!coreGuestRange(guest,p,unit))return null
    const end=Math.min(guest.length,p+unit*32768)
    for(let i=p;i+unit<=end;i+=unit){
        if(!guest[i]&&(!wide||!guest[i+1]))
            return new TextDecoder(wide?'utf-16le':'utf-8',{ignoreBOM:true}).decode(guest.slice(p,i))
    }
    return null
}

export function coreTempPath(variable){
    const path=variable('TMP')||variable('TEMP')||variable('USERPROFILE')||'C:\\WINDOWS'
    return path.replace(/[\\/]+$/,'')+'\\'
}

export function coreExpandEnvironment(view,input,out,size,variable,error){
    if(input===null){error(998);return 0}
    let expanded='',start=0
    for(const token of input.matchAll(/%([^%]+)%/g)){
        expanded+=input.slice(start,token.index)+(variable(token[1])??token[0])
        if(expanded.length>=32767){error(206);return 0}
        start=token.index+token[0].length
    }
    expanded+=input.slice(start)
    const need=new TextEncoder().encode(expanded).length+1
    if(need>32767){error(206);return 0}
    if(size<need)return need
    if(!coreGuestRange(view,out,need)){error(998);return 0}
    corePathResult(view,expanded,out,size,false,0,error)
    return need
}

export function coreTempFile(view,path,prefix,unique,out,wide,dir,create,error){
    if(path===null||prefix===null){error(998);return 0}
    const length=s=>wide?s.length:new TextEncoder().encode(s).length
    if(length(path)>246){error(111);return 0}
    prefix=prefix.slice(0,3)
    if(!path||/[\\/:*?"<>|]/.test(prefix)){error(123);return 0}
    if(!unique&&!dir(path)){error(3);return 0}
    const stem=path.replace(/[\\/]+$/,'')+'\\'+prefix
    for(let id=unique?unique&65535:1;id<=65535;id++){
        const name=stem+id.toString(16).toUpperCase()+'.tmp'
        const size=length(name)+1
        if(size>260){error(111);return 0}
        // Check the destination before exclusive creation so a failed write cannot leak a file.
        if(!coreGuestRange(view,out,size*(wide?2:1))){error(998);return 0}
        if(!unique&&(dir(name)||!create(name)))continue
        corePathResult(view,name,out,size,wide,0,error)
        return unique||id
    }
    error(80);return 0
}

// Process-local CF_TEXT. Clipboard ownership transfers only after EmptyClipboard.
// The state map is part of the guest checkpoint. Never read the host clipboard.
export function coreClipboard(guest,{alloc,release},thread,error){
    const state=new Map()
    function session(){
        if(!state.has(0))state.set(0,{next:0x46000000,thread:0,window:0,owner:0,text:0})
        return state.get(0)
    }
    function fail(code){error(code);return 0}
    function drop(handle){
        if(!handle)return
        release(state.get(handle).address)
        state.delete(handle)
    }
    function exit(id){
        const s=state.get(0)
        if(s&&s.thread===id){s.thread=0;s.window=0}
    }
    function invoke(name,a,b){
        const s=session(),block=a?state.get(a):null
        switch(name){
        case 'GlobalAlloc':{
            const movable=!!(a&2)
            if(a&~0x42||movable&&!b)return fail(87)
            if(b>=guest.length||movable&&s.next>0xffffffff)return fail(8)
            let address
            try{address=alloc(Math.max(1,b))}
            catch(e){if(e?.message?.startsWith('heap exhausted'))return fail(8);throw e}
            if(!address)return fail(8)
            if(a&64)guest.fill(0,address,address+b)
            const handle=movable?s.next++:address
            state.set(handle,{address,movable,locks:0})
            return handle
        }
        case 'GlobalFree':
            if(!a)return 0
            if(!block||a===s.text){error(6);return a}
            drop(a);return 0
        case 'GlobalLock':
            if(!block)return fail(6)
            if(block.movable)block.locks++
            return block.address
        case 'GlobalUnlock':
            if(!block)return fail(6)
            if(!block.movable)return 1
            if(!block.locks)return fail(158)
            if(--block.locks)return 1
            error(0);return 0
        case 'OpenClipboard':
            if(s.thread)return 0
            s.thread=thread();s.window=a;return 1
        case 'CloseClipboard':
            if(s.thread!==thread())return 0
            exit(s.thread);return 1
        case 'EmptyClipboard':
            if(s.thread!==thread())return 0
            drop(s.text);s.text=0;s.owner=s.window;return 1
        case 'SetClipboardData':{
            const item=state.get(b)
            if(s.thread!==thread()||!s.owner||s.owner!==s.window||a!==1||!item?.movable||item.locks)return 0
            if(s.text!==b)drop(s.text)
            s.text=b;return b
        }
        case 'IsClipboardFormatAvailable':return +(a===1&&!!s.text)
        case 'GetClipboardData':return s.thread===thread()&&a===1?s.text:0
        default:throw Error('unknown guest clipboard operation '+name)
        }
    }
    return {state,invoke,exit}
}

// ReBF2 uses a single virtual desktop with a 24-pixel caption and no side borders.
export function coreWindowInfo(view,out,win,active,error){
    if(!win){error(1400);return 0}
    if(!out||out>view.byteLength-60){error(998);return 0}
    if(view.getUint32(out,true)!==60){error(87);return 0}
    const x=win.x|0,y=win.y|0,right=x+win.width,bottom=y+win.height
    const inset=win.height-(win.clientHeight??win.height)
    const style=((win.style??0)&~0x10000000)|(win.visible?0x10000000:0)
    const fields=[x,y,right,bottom,x,y+inset,right,bottom,style,win.exstyle??0,+active,0,0]
    fields.forEach((v,i)=>view.setUint32(out+4+i*4,v,true))
    view.setUint16(out+56,win.atom??0,true)
    view.setUint16(out+58,0x0501,true)
    return 1
}

// Decode the 28-byte x86 INPUT union before delivery. No host input is generated.
export function coreKeyBatch(view,count,ptr,size,resolve,deliver,error){
    if(!count||size!==28){error(87);return 0}
    if(!ptr||ptr>view.byteLength-count*size){error(998);return 0}
    const record=p=>{
        if(view.getUint32(p,true)!==1)return null
        const vk=view.getUint16(p+4,true),scan=view.getUint16(p+6,true),flags=view.getUint32(p+8,true)
        if(flags&~11)return null
        return resolve(vk,scan,flags)
    }
    for(let i=0;i<count;i++)if(!record(ptr+i*size)){error(87);return 0}
    for(let i=0;i<count;i++)deliver(record(ptr+i*size))
    return count
}

// The pseudo handle denotes the current guest only. Older checkpoints
// predate access masks and contain the current-process marker alone.
// Metadata-only MINIDUMP_NORMAL for the synthetic XP guest. No host state,
// guest memory ranges, stack contents or callback execution.
export function coreModuleDump(pid,images){
    const system=68,misc=system+56,list=misc+24
    const csd=list+4+108*images.length
    // Leave a zero terminator after each counted UTF-16 string and align RVAs.
    const stringBytes=s=>(4+2*s.length+2+3)&~3
    const names=csd+stringBytes('')
    const bytes=new Uint8Array(names+images.reduce((n,[s])=>n+stringBytes(s),0))
    const view=new DataView(bytes.buffer)
    const word=(offset,v)=>view.setUint32(offset,v,true)
    const fields=(offset,values)=>values.forEach((v,i)=>word(offset+i*4,v))
    fields(0,[0x504d444d,42899,3,32])
    fields(32,[7,56,system,15,24,misc,4,csd-list,list])
    fields(system,[6<<16,0x01010000,5,1,2600,2,csd])
    fields(misc,[24,1,pid])
    word(list,images.length)
    let pos=names
    for(const [i,[name,image]] of images.entries()){
        fields(list+4+i*108,[image.base,0,image.size,0,0,pos])
        word(pos,name.length*2)
        for(let j=0;j<name.length;j++)view.setUint16(pos+4+2*j,name.charCodeAt(j),true)
        pos+=stringBytes(name)
    }
    return bytes
}

export function coreProcessError(handles,id,required){
    if(id===0xffffffff)return 0
    const item=handles.get(id)
    if(item?.process!==1)return 6
    return item.access===undefined||(item.access&required)===required?0:5
}

// A guest token never carries host privileges. A known LUID can be looked
// up even though the empty token cannot enable it.
export function coreProcessToken(handles,next,view,read,error){
    const valid=(p,n)=>coreGuestRange(view,p,n)
    const fail=code=>{error(code);return 0}
    const put=(p,x)=>view.setUint32(p,x,true)
    const ids=new Map([['sedebugprivilege',20],['seincreasequotaprivilege',5],
        ['sebackupprivilege',17],['serestoreprivilege',18],['seshutdownprivilege',19],
        ['sesystemtimeprivilege',12],['seincreasebasepriorityprivilege',14]])
    return {
        open(id,access,out){
            const code=coreProcessError(handles,id,0x400)
            if(code)return fail(code)
            if(!valid(out,4))return fail(998)
            if(access&~0x28)return fail(5)
            const token=next()
            handles.set(token,{kind:'processToken',access})
            put(out,token)
            return 1
        },
        lookup(system,name,out){
            if(!valid(name,1)||!valid(out,8))return fail(998)
            let id
            try{
                if(system&&read(system))return fail(1722)
                id=ids.get(read(name).toLowerCase())
            }catch{return fail(998)}
            if(!id)return fail(1313)
            put(out,id);put(out+4,0)
            return 1
        },
        adjust(id,disable,state,size,previous,needed){
            const token=handles.get(id)
            if(token?.kind!=='processToken')return fail(6)
            const required=previous?0x28:0x20
            if((token.access&required)!==required)return fail(5)
            let count=0
            if(!disable){
                if(!valid(state,4))return fail(998)
                count=view.getUint32(state,true)
                if(!valid(state,4+12*count))return fail(998)
            }
            if(previous){
                if(!valid(needed,4))return fail(998)
                put(needed,4)
                if(size<4)return fail(122)
                if(!valid(previous,4))return fail(998)
                put(previous,0)
            }
            error(count?1300:0)
            return 1
        }
    }
}

export function coreProcessStatus(handles,view,id,out,error){
    const code=coreProcessError(handles,id,0x400)
    if(code||!coreGuestRange(view,out,4)){error(code||998);return 0}
    view.setUint32(out,259,true)
    return 1
}

// Offline dialogs choose the default button. No browser modal or nested
// message loop is entered. The caller remains responsible for diagnostics.
export function coreMessageChoice(style){
    const sets=[[1],[1,2],[3,4,5],[6,7,2],[6,7],[4,2],[2,10,11]]
    const row=sets[style&15]??sets[0]
    return row[style>>>8&15]??row[0]
}

// Directory changes are process-local. Use the same canonical keys as the
// mounted guest filesystem and wake waiters only after a successful mutation.
export function coreDirectoryChanges(handles,next,notify,error){
    const fail=code=>{error(code);return 0}
    function open(path,recursive,mask,exists){
        if(!mask||mask&~0x17f){fail(87);return -1}
        if(!path||!exists(path)){fail(3);return -1}
        const id=next()
        handles.set(id,{kind:'change',prefix:path+'/',recursive:!!recursive,mask,signaled:false})
        return id
    }
    function change(path,bits){
        for(const h of handles.values()){
            if(h?.kind!=='change'||h.signaled||!(h.mask&bits)||!path.startsWith(h.prefix))continue
            if(!h.recursive&&path.indexOf('/',h.prefix.length)>=0)continue
            h.signaled=true
            notify(h)
        }
    }
    function reset(id,close){
        const h=handles.get(id)
        if(h?.kind!=='change')return fail(6)
        if(close)handles.delete(id)
        else h.signaled=false
        return 1
    }
    return {open,change,reset}
}

// A handle can disappear while the scheduler still owns a task. Keep the
// task object, not its numeric handle, in pending waits and saved contexts.
export function coreKernelHandles({handles,next,threads,pid,view,error,start,clock}){
    const fail=(code,result=0)=>{error(code);return result}
    const add=object=>{
        const id=next()
        handles.set(id,object)
        return id
    }
    const thread=id=>id===0xfffffffe?threads.current:handles.get(id)
    const waited=value=>value===-1?fail(6,-1):value
    // Process-wide guest metadata only. Never change host scheduling.
    const classes=new Set([0x20,0x40,0x80,0x100,0x4000,0x8000])
    const levels=new Set([-15,-2,-1,0,1,2,15])
    let priorityClass=0x20
    return {
        priority(id,value){
            const query=value===undefined
            const status=coreProcessError(handles,id,query?0x400:0x200)
            if(status)return fail(status)
            if(query)return priorityClass
            if(!classes.has(value))return fail(87)
            priorityClass=value
            return 1
        },
        threadPriority(id,value){
            const task=thread(id)
            const query=value===undefined
            if(task?.kind!=='thread')return fail(6,query?0x7fffffff:0)
            if(query)return task.priority??0
            if(task.done)return fail(5)
            if(!levels.has(value|0))return fail(87)
            task.priority=value|0
            return 1
        },
        restorePriority(value=0x20,level=0){
            if(!levels.has(level))throw Error('invalid guest thread priority')
            if(!classes.has(value))throw Error('invalid guest process priority')
            priorityClass=value
            threads.current.priority=level
        },
        process(access,inherit,target){
            if(target!==pid)return fail(87)
            return add({process:1,access,inherit:!!inherit})
        },
        create(size,entry,arg,flags,out){
            if(out&&!coreGuestRange(view,out,4))return fail(998)
            const task=threads.create(entry,arg,size,!!(flags&4))
            if(!task)return fail(8)
            const handle=add(task)
            if(out)view.setUint32(out,task.id,true)
            return handle
        },
        resume(id){
            const task=handles.get(id)
            if(task?.kind!=='thread')return fail(6,-1)
            const count=task.suspended
            if(count)task.suspended--
            return count
        },
        terminate(id,code){
            const status=threads.terminate(thread(id),code)
            return status?fail(status):1
        },
        status(id,out){
            const task=thread(id)
            if(task?.kind!=='thread')return fail(6)
            if(!coreGuestRange(view,out,4))return fail(998)
            view.setUint32(out,task.done?task.code:259,true)
            return 1
        },
        times(process,id,creation,exit,kernel,user){
            if(process){
                const status=coreProcessError(handles,id,0x400)
                if(status)return fail(status)
            }else if(thread(id)?.kind!=='thread')return fail(6)
            if(![creation,exit,kernel,user].every(p=>coreGuestRange(view,p,8)))return fail(998)
            // Guest clock approximation, no per-thread CPU accounting.
            view.setBigUint64(creation,coreFileTime(Math.floor(clock.timeOrigin+start)),true)
            view.setBigUint64(exit,0n,true)
            view.setBigUint64(kernel,0n,true)
            view.setBigUint64(user,BigInt(Math.floor((clock.now()-start)*10000)),true)
            return 1
        },
        sync(kind,name,initial,limit){
            return coreOpenSync(handles,next,kind,name,()=>{
                if(kind==='CreateMutexA')return {locked:+!!initial,owner:initial?threads.id:0}
                if(kind==='CreateEventA')return {manual:!!initial,signaled:!!limit}
                if(kind!=='CreateSemaphoreA')throw Error(kind)
                return (initial|0)>=0&&(limit|0)>0&&initial<=limit?{count:initial,max:limit}:null
            },error)
        },
        wait(id,timeout){
            const object=handles.get(id)
            return object?waited(threads.wait(object,timeout)):fail(6,-1)
        },
        waitMany(count,address,all,timeout){
            if(!count||count>64||!coreGuestRange(view,address,count*4))return fail(87,-1)
            const ids=Array.from({length:count},(_,i)=>view.getUint32(address+4*i,true))
            if(new Set(ids).size!==count)return fail(87,-1)
            return waited(threads.waitMany(ids.map(id=>handles.get(id)),!!all,timeout))
        }
    }
}

export function coreCleanupThread(handles,id,release,services){
    for(const service of services)service.exit(id)
    for(const prefix of ['ws.hostent.','ws.inet_ntoa.','ws.protoent.','ws.servent.','crt.tm.','crt.asctime.','crt.strerror.']){
        const key=prefix+id
        if(handles.has(key)){release(handles.get(key));handles.delete(key)}
    }
    coreThreadExit(handles,id)
}

// In-session DATA_BLOB round trips only. This format is private to
// this VM. Windows DPAPI records and records from other VMs fail closed.
export function sessionProtection({guest,get,put,alloc,release,teb}){
    const buffers=new Map()
    let key
    function free(ptr){
        if(!ptr)return 0
        const length=buffers.get(ptr)
        if(length===undefined)return ptr
        guest.fill(0,ptr,ptr+length)
        buffers.delete(ptr)
        release(ptr)
        return 0
    }
    function copy(bytes){
        const ptr=alloc(bytes.length||1)
        guest.set(bytes,ptr)
        buffers.set(ptr,bytes.length)
        return ptr
    }
    function valid(p,n){return p>0&&p+n<=guest.length}
    function blob(p,limit=1048576){
        if(!valid(p,8))throw Error()
        const n=get(p),src=get(p+4)
        if(n>limit||n&&!valid(src,n))throw Error()
        return guest.slice(src,src+n)
    }
    async function invoke(name,[input,description,entropy,reserved,prompt,flags,output]){
        const seal=name==='CryptProtectData'
        const fail=code=>{put(teb+52,code);return 0}
        if(!valid(output,8))return fail(87)
        put(output,0);put(output+4,0)
        if(!seal&&description){
            if(!valid(description,4))return fail(87)
            put(description,0)
        }
        if(reserved||prompt||flags&~1)return fail(50)
        let data,aad,label=new Uint8Array(2)
        try{
            data=blob(input,seal?1048576:1048576+65564)
            aad=entropy?blob(entropy):new Uint8Array()
            if(seal&&description){
                let end=description
                while(true){
                    if(!valid(end,2)||end-description>=65534)return fail(87)
                    end+=2
                    if(!guest[end-2]&&!guest[end-1])break
                }
                label=guest.slice(description,end)
            }
        }catch{return fail(87)}
        let ptr=0
        try{
            const subtle=globalThis.crypto.subtle
            key??=subtle.generateKey({name:'AES-GCM',length:256},false,['encrypt','decrypt'])
            if(seal){
                const iv=crypto.getRandomValues(new Uint8Array(12))
                const plain=new Uint8Array(2+label.length+data.length)
                new DataView(plain.buffer).setUint16(0,label.length,true)
                plain.set(label,2);plain.set(data,2+label.length)
                const encrypted=await subtle.encrypt({name:'AES-GCM',iv,additionalData:aad},await key,plain)
                data=new Uint8Array(iv.length+encrypted.byteLength)
                data.set(iv);data.set(new Uint8Array(encrypted),iv.length)
            }else{
                if(data.length<32)return fail(13)
                const plain=await subtle.decrypt({name:'AES-GCM',iv:data.subarray(0,12),additionalData:aad},await key,data.subarray(12))
                const n=new DataView(plain).getUint16(0,true)
                label=new Uint8Array(plain,2,n)
                data=new Uint8Array(plain,2+n)
            }
            ptr=copy(data)
            if(!seal&&description)put(description,copy(label))
            put(output,data.length);put(output+4,ptr)
            return 1
        }catch{free(ptr);return fail(13)}
    }
    return {invoke,free}
}

// Project desired access onto FILE_SHARE_READ, WRITE and DELETE. Attribute
// queries alone take no data access and do not reserve a share category.
function coreFileAccess(access){
    return (access&0xb0000021?1:0)|(access&0x50000006?2:0)|(access&0x10010000?4:0)
}

export function coreShareAllowed(handles,file,access,share){
    if(!file)return true
    const requested=coreFileAccess(access)
    if(!requested)return true
    for(const h of handles.values()){
        if(h?.f!==file||h.access===undefined)continue
        const held=coreFileAccess(h.access)
        if(held&&((requested&~h.share)||(held&~share)))return false
    }
    return true
}

export function coreOpenFile(path,access,share,disposition,flags,{fs,handles,next,recordings,mappings,error}){
    const fail=code=>{error(code);return -1}
    if(disposition<1||disposition>5||share&~7)return fail(87)
    if(disposition===5&&!(access&0x50000002))return fail(5)
    const file=fs.stat(path)
    if(file&&disposition===1)return fail(80)
    const truncate=disposition===2||disposition===5
    if(file?.readOnly&&(access&0x50000006||truncate))return fail(5)
    if(recordings.has(file))return fail(32)
    if(truncate&&mappings.active(file))return fail(1224)
    // Test both directions before fs.open can truncate or notify watchers.
    if(!coreShareAllowed(handles,file,truncate?access|2:access,share))return fail(32)
    const h=fs.open(path,disposition)
    if(!h)return fail(file?80:2)
    h.overlapped=!!(flags&0x40000000)
    h.access=access
    h.share=share
    const id=next()
    handles.set(id,h)
    if(file&&(disposition===2||disposition===4))error(183)
    return id
}


// One explicit observer per guest process. It receives copies of guest state,
// never references to writable CPU or memory views.
export function coreGuestDebugger(){
    let receiver
    return {
        attach(callback){
            if(typeof callback!=='function')throw new TypeError('guest debug callback required')
            if(receiver)throw Error('guest debugger already attached')
            const token={callback}
            receiver=token
            return ()=>{if(receiver===token)receiver=undefined}
        },
        get attached(){return !!receiver},
        output(message,thread,registers){
            if(receiver)receiver.callback({message,thread,registers:Array.from(registers)})
        }
    }
}

// Keep the process-relative tick count separate from wall time and the
// absolute monotonic performance counter. Each API reads at most one clock.
export function coreClock(view,api,out,start,monotonic=()=>performance.now(),wall=Date.now){
    switch(api){
    case 'timeGetTime':case 'GetTickCount':case 'clock':
        return Math.floor(monotonic()-start)>>>0
    case 'QueryPerformanceCounter':case 'QueryPerformanceFrequency':
        view.setBigUint64(out,api==='QueryPerformanceFrequency'?1000000n:BigInt(Math.floor(monotonic()*1000)),true)
        return 1
    case 'GetSystemTimeAsFileTime':
        view.setBigUint64(out,coreFileTime(wall()),true)
        return 0
    case 'time':{
        const seconds=Math.floor(wall()/1000)
        if(out)view.setUint32(out,seconds,true)
        return seconds
    }
    default:throw Error('unexpected guest clock '+api)
    }
}
