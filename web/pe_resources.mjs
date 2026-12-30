import {coreConvertText,coreGuestRange,coreSingleBytePage} from './win32.mjs'

// PE32 resource offsets are relative to the resource root, except for the
// leaf payload RVA. Keep both HRSRC and HGLOBAL in guest address space.
export function corePeResources(view,images,ansi,error){
    const u16=p=>view.getUint16(p,true),u32=p=>view.getUint32(p,true)
    const fail=code=>{error(code);return 0}
    const lower=s=>s.replace(/[A-Z]/g,ch=>ch.toLowerCase())
    function key(p,wide){
        if(p<=65535)return p
        let s=''
        const unit=wide?2:1
        for(let i=0;i<=65535&&p<=view.byteLength-unit;i++,p+=unit){
            const c=wide?u16(p):view.getUint8(p)
            if(!c){
                if(/^#[0-9]+$/.test(s)){
                    const id=Number(s.slice(1))
                    return id<=65535?id:null
                }
                return lower(s)
            }
            s+=!wide&&c>=128?ansi[c-128]:String.fromCharCode(c)
        }
        return null
    }
    function visit(image,fn){
        const {base,size,rva,bytes}=image
        if(!rva||bytes<16||rva+bytes>size||base+size>view.byteLength)return false
        const root=base+rva
        let budget=bytes
        function walk(off,level,type,name){
            if(off+16>bytes)return false
            const count=u16(root+off+12)+u16(root+off+14)
            if(off+16+8*count>bytes||(budget-=1+count)<0)return false
            for(let i=0;i<count;i++){
                const p=root+off+16+8*i,raw=u32(p),v=u32(p+4),target=v&0x7fffffff
                let id=raw
                if(raw>>>31){
                    const start=raw&0x7fffffff
                    if(level===2||start+2>bytes)return false
                    const n=u16(root+start)
                    if(start+2+2*n>bytes||(budget-=n)<0)return false
                    let text=''
                    for(let j=0;j<n;j++)text+=String.fromCharCode(u16(root+start+2+j*2))
                    id=lower(text)
                }else if(raw>65535)return false
                if(level<2){
                    if(!(v>>>31)||!walk(target,level+1,level?type:id,level?id:null))return false
                }else{
                    if(v>>>31||target+16>bytes)return false
                    const entry=root+target,offset=u32(entry),length=u32(entry+4)
                    if(!offset||offset+length>size)return false
                    fn({type,name,lang:id,entry,data:base+offset,length})
                }
            }
            return true
        }
        return walk(0,0,null,null)
    }
    function lookup(api,h,id,type,lang=0){
        const lock=api==='LockResource'
        if(api==='FreeResource')return 0
        const image=images(lock?h:0,lock?0:h)
        if(!image)return fail(lock?1812:126)
        const find=api.startsWith('FindResource')
        let name,found,rank=4,missing=find?1813:1812
        if(find){
            const wide=api.endsWith('W')
            name=key(id,wide);type=key(type,wide)
            if(name===null||type===null)return fail(87)
        }
        if(!visit(image,item=>{
            if(!find){
                if(lock?item.data===h:item.entry===id)found=item
                return
            }
            if(item.type!==type)return
            missing=Math.max(missing,1814)
            if(item.name!==name)return
            missing=1815
            if(lang&&item.lang!==lang)return
            const priority=item.lang===lang?0:item.lang===1033?1:2
            if(priority<rank){found=item;rank=priority}
        }))return fail(1812)
        if(!found)return fail(missing)
        return find?found.entry:api==='SizeofResource'?found.length:found.data
    }
    return lookup
}

// RT_STRING contains sixteen length-prefixed UTF-16 strings per block.
// Accept a guest resolver so the caller controls the module namespace.
// Single-byte pages only. Never enter the LoadStringW pointer-return mode.
export function coreLoadStringA(view,lookup,error,page=1252){
    if(!coreSingleBytePage(page))throw Error('expected a single-byte resource code page')
    const fail=code=>{error(code);return 0}
    return function LoadStringA(instance,id,out,capacity){
        if((capacity|0)<=0||!Number.isInteger(id)||id<0||id>0xffff)return fail(87)
        const block=lookup('FindResourceW',instance,1+(id>>>4),6)
        if(!block)return 0
        const start=lookup('LoadResource',instance,block)
        const bytes=lookup('SizeofResource',instance,block)
        if(!start||!bytes||!coreGuestRange(view,start,bytes))return fail(1812)
        const end=start+bytes
        let p=start
        for(let slot=0;slot<=(id&15);slot++){
            if(p+2>end)return fail(1812)
            const units=view.getUint16(p,true)
            p+=2
            if(p+2*units>end)return fail(1812)
            if(slot===(id&15)){
                const n=Math.min(units,capacity-1)
                if(!coreGuestRange(view,out,n+1))return fail(998)
                if(n&&coreConvertText(view,true,page,0,p,n,out,n,0,0,error)!==n)return 0
                view.setUint8(out+n,0)
                return n
            }
            p+=2*units
        }
    }
}
