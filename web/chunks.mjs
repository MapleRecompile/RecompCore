async function digest(bytes) {
    const hash = await crypto.subtle.digest('SHA-256',bytes)
    return Array.from(new Uint8Array(hash), n=>n.toString(16).padStart(2,'0')).join('')
}

// Batch contiguous 1 MiB blocks without changing the hash boundaries.
export async function verify(file, meta, writer) {
    if (file.size !== meta.bytes) return false
    let at=0
    for(let i=0;i<meta.chunks.length;i+=4){
        const batch=meta.chunks.slice(i,i+4)
        const start=at
        for(const {offset,length} of batch){
            if(offset!==at || length<=0 || length>1048576) return false
            at+=length
        }
        const bytes=new Uint8Array(await file.slice(start,at).arrayBuffer())
        if(bytes.length!==at-start) return false
        const valid=await Promise.all(batch.map(async ({offset,length,sha256})=>
            await digest(bytes.subarray(offset-start,offset-start+length))===sha256))
        if(!valid.every(Boolean)) return false
        if(writer) await writer.write(bytes)
    }
    return at===file.size
}
