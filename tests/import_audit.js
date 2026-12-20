// Insert only in temporary copies of the two JS hosts. Retain hashes, never
// guest buffer contents. These synchronous calls return on the invoking stack.
    const auditWords=new Map(Object.entries({
        GetFileSize:2,GetFileSizeEx:2,SetFilePointer:4,ReadFile:5,WriteFile:5,
        GetLastError:0,SetLastError:1,GetProcAddress:2,CloseHandle:1,CreateMutexA:3,
        CoInitialize:1,CoUninitialize:0,CoCreateInstance:5,VariantInit:1,VariantClear:1,
        TlsGetValue:1,TlsSetValue:2,TlsFree:1,TlsAlloc:0
    }))
    function hostSlow(dll,s,key,sp,ret,a,b,c,d){
        if(!auditWords.has(s))return originalSlow(dll,s,key,sp,ret,a,b,c,d)
        const thread=threads.id
        const result=originalSlow(dll,s,key,sp,ret,a,b,c,d)
        if(r[4]!==sp+4+4*auditWords.get(s)||r[8]!==ret||threads.id!==thread)
            throw Error('import stack or thread mismatch '+key)
        const hash=createHash('sha256')
        function include(p,n){
            if(!p)return
            if(p+n>guest.length)throw Error('invalid output '+key)
            hash.update(guest.subarray(p,p+n))
        }
        if(s==='ReadFile'||s==='WriteFile'){
            include(d,4)
            if(s==='ReadFile'&&r[0]&&d)include(b,get(d))
        }
        if(s==='GetFileSize')include(b,4)
        if(s==='GetFileSizeEx')include(b,8)
        if(s==='SetFilePointer')include(c,4)
        if(s==='VariantInit'||s==='VariantClear')include(a,16)
        if(s==='CoCreateInstance')include(get(sp+20),4)
        globalThis.audit.push([key,thread,sp,...r,get(teb+52),hash.digest('hex')])
        return result
    }
