// PE32 VS_VERSION_INFO. The caller supplies an image/path resolver and owns
// the returned buffer. Keep the resource intact. Use a second, disjoint area
// in the same buffer for stable single-byte ANSI pointers (one per value).
import {coreConvertText,coreGuestRange,coreGuestString} from './win32.mjs'

export function coreFileVersionA(view,resolve,error){
    const guest=new Uint8Array(view.buffer,view.byteOffset,view.byteLength)
    const word=p=>view.getUint16(p,true)
    const aligned=n=>Math.ceil(n/4)*4
    const put=(p,v)=>view.setUint32(p,v,true)
    const fail=code=>{error(code);return 0}
    function node(base,start,end){
        if(start+8>end)return null
        const limit=start+word(start),len=word(start+2),type=word(start+4)
        if(limit>end||type>1)return null
        let at=start+6,key=''
        while(at+2<=limit&&word(at)){
            key+=String.fromCharCode(word(at))
            at+=2
        }
        if(at+2>limit)return null
        const value=base+aligned(at+2-base),bytes=len*(type?2:1)
        if(value+bytes>limit)return null
        return {key:key.toLowerCase(),value,type,len,children:value+aligned(bytes),limit}
    }
    function root(base,n){
        if(!coreGuestRange(guest,base,n))return null
        const r=node(base,base,base+n)
        if(!r||r.key!=='vs_version_info'||r.type!==0||r.len!==52||
           view.getUint32(r.value,true)!==0xfeef04bd)return null
        return r
    }
    function resource(file){
        const image=resolve(file)
        if(!image)return null
        const r=root(image.data,image.length)
        if(!r){error(1812);return null}
        return {src:image.data,length:r.limit-image.data}
    }
    function GetFileVersionInfoSizeA(file,handle){
        if(handle){
            if(!coreGuestRange(guest,handle,4))return fail(998)
            put(handle,0)
        }
        const r=resource(file)
        return r?2*r.length:0
    }
    function GetFileVersionInfoA(file,unused,size,out){
        const r=resource(file)
        if(!r)return 0
        const n=Math.min(size,2*r.length)
        if(!n||!coreGuestRange(guest,out,n))return fail(998)
        const copied=Math.min(n,r.length)
        guest.copyWithin(out,r.src,r.src+copied)
        if(n>copied)guest.fill(0,out+copied,out+n)
        if(n<2*r.length)return fail(122)
        // The tag rejects truncated, uninitialized or unrelated buffers.
        put(out+r.length,0x31524556)
        return 1
    }
    function VerQueryValueA(base,path,out,length){
        if(!coreGuestRange(guest,base,2)||!coreGuestRange(guest,out,4)||
           !coreGuestRange(guest,length,4))return fail(998)
        const size=word(base)
        if(!coreGuestRange(guest,base,2*size))return fail(998)
        let entry=root(base,size)
        if(!entry||view.getUint32(base+size,true)!==0x31524556)return fail(1812)
        const query=coreGuestString(guest,path)?.toLowerCase()
        if(!query||!query.startsWith('\\'))return fail(87)
        const parts=query==='\\'?[]:query.slice(1).split('\\')
        if(parts.length>3||parts.includes(''))return fail(87)
        for(const key of parts){
            let found=null
            for(let pos=entry.children;pos<entry.limit;){
                const child=node(base,pos,entry.limit)
                if(!child)return fail(1812)
                if(child.key===key){found=child;break}
                pos=base+aligned(child.limit-base)
            }
            if(!found)return fail(1814)
            entry=found
        }
        if(!entry.len)return fail(1814)
        let ptr=entry.value,n=entry.len
        if(entry.type){
            if(word(ptr+2*n-2)!==0)return fail(1812)
            const count=coreConvertText(view,true,1252,0,ptr,n,ptr+size,n,0,0,error)
            if(!count)return 0
            ptr+=size
            n=count
        }
        put(out,ptr)
        put(length,n)
        return 1
    }
    return {GetFileVersionInfoSizeA,GetFileVersionInfoA,VerQueryValueA}
}
