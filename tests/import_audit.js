// Only the two private probe copies load this code. Compare the complete
// CPU image, thread, guest error slots and bounded call-specific effects.
// Keep just a digest so guest data never reaches the report.
    function auditStart(key,sp,words){
        const h=createHash('sha256')
        const state=()=>{
            h.update(cpuBytes)
            h.update(JSON.stringify([threads.id,threads.blocked,get(teb+52),get(teb+0x400)]))
        }
        function include(p,n){
            if(!p||!n)return
            if(!Number.isSafeInteger(n)||n<0||p<0||p+n>guest.length)
                throw Error('invalid output range '+key)
            h.update(JSON.stringify([p,n]))
            h.update(guest.subarray(p,p+n))
        }
        state()
        include(sp,4*(1+words))
        const arg=i=>get(sp+4*i)
        const a=arg(1),b=arg(2),c=arg(3),d=arg(4),e=arg(5),f=arg(6)
        const name=key.slice(key.indexOf('!')+1)
        function file(id){
            const entry=handles.get(id)
            h.update(JSON.stringify([!!entry,entry?.pos,entry?.eof,entry?.f?.size]))
        }
        function variant(p){
            include(p,16)
            if(p&&get(p)===8){
                const ptr=get(p+8)
                if(ptr)include(ptr-4,6+get(ptr-4))
            }
        }
        if(name==='WriteFile')include(b,c)
        if(name==='VariantClear')variant(a)
        if(name==='SetFilePointer')include(c,4)
        if(name==='_initterm')include(a,b-a)
        if(name==='fseek'||name==='ftell'||name==='ReadFile'||name==='WriteFile')file(a)
        return ()=>{
            state()
            const result=r[0]
            switch(name){
            case 'ReadFile':case 'WriteFile':
                file(a);include(d,4)
                if(name==='ReadFile'&&result&&d)include(b,get(d))
                break
            case 'GetFileSize':include(b,4);break
            case 'GetFileSizeEx':include(b,8);break
            case 'SetFilePointer':file(a);include(c,4);break
            case 'fopen':case 'CreateFileW':file(result);break
            case 'ftell':case 'fseek':case 'CloseHandle':case 'FindClose':file(a);break
            case 'FindFirstFileW':case 'FindNextFileW':include(b,592);break
            case 'GetStartupInfoA':include(a,68);break
            case 'GlobalMemoryStatus':include(a,32);break
            case 'GetCurrentDirectoryW':include(b,2*Math.min(a,result+1));break
            case 'GetSystemTimeAsFileTime':include(a,8);break
            case 'GetThreadTimes':for(const p of [b,c,d,e])include(p,8);break
            case 'InterlockedIncrement':case 'InterlockedDecrement':case 'time':include(a,4);break
            case 'RegOpenKeyA':include(c,4);break
            case 'RegOpenKeyExA':include(e,4);break
            case 'VariantInit':case 'VariantClear':variant(a);break
            case 'CoCreateInstance':include(e,4);break
            case 'GetProp':variant(c);break
            case 'GetRootContainer':case 'GetNumberOfChildContainers':include(b,4);break
            case 'GetChildContainer':include(c,4);break
            case 'EnumChildContainerNames':include(c,d*2);break
            case 'GetAdapterIdentifier':include(d,1100);break
            case 'GetAdapterDisplayMode':include(c,16);break
            case 'SHGetFolderPathW':if(!result)include(e,2*(wideStr(e).length+1));break
            case 'WideCharToMultiByte':case 'MultiByteToWideChar':
                include(e,Math.min(f,result)*(name==='WideCharToMultiByte'?1:2));break
            case 'wcstombs':case 'mbstowcs':
                include(a,Math.min(c,result+1)*(name==='wcstombs'?1:2));break
            case 'strtol':case 'strtoul':case 'strtod':include(b,4);break
            case 'sprintf':include(a,result+1);break
            case '_vsnprintf':include(a,Math.min(b,result+1));break
            case 'strncpy':include(a,c);break
            case '__getmainargs':include(a,4);include(b,4);include(c,4);break
            case '__dllonexit':include(b,4);include(c,4);include(get(b),get(c)-get(b));break
            }
            globalThis.audit.push([key,h.digest('hex')])
        }
    }
