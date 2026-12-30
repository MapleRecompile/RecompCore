"""x86 import contracts. A registered shim does not prove API semantics."""
from dataclasses import dataclass, replace
from pathlib import Path
import re


@dataclass(frozen=True)
class Contract:
    convention: str
    words: int | None
    implementation: str
    returns: str = 'unknown'
    error: str = 'unknown'
    blocking: bool | None = None
    thread: str = 'guest'
    browser: str = 'unknown'
    status: str = 'unverified'

    def check(self, before, after):
        if self.words is not None and (type(self.words) is not int or self.words<0):
            raise ValueError('invalid x86 stack size')
        if self.convention in ('cdecl','x87'):
            pop = 0
        elif self.convention in ('stdcall','thiscall','fastcall') and self.words is not None:
            # words counts stack slots only, excluding ECX and EDX.
            pop = self.words
        else:
            raise ValueError('unknown signature')
        if after != (before + 4 + 4*pop) & 0xffffffff:
            raise ValueError('unbalanced x86 stack')


class Registry(dict):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.duplicates=set()
        self.chains={}

    def register(self, dll, api, contract):
        key = (dll.lower(), api)
        if key in self:
            raise ValueError(('duplicate' if self[key] == contract else 'conflict', key))
        self[key] = contract

    def resolve(self, dll, api):
        return self[dll.lower(), api]


def kit_registry(runtime: Path):
    result = shim_registry(sorted(runtime.glob('*.cpp')))
    source = runtime/'oleaut32.cpp'
    if source.exists():
        macro = '#define O(name, n) {"OLEAUT32.dll", #name, n, o_##name}'
        _,found,body = source.read_text().partition(macro)
        if not found or '#undef O' not in body:
            raise ValueError('unknown OLE automation shim table')
        for name,n in re.findall(r'\bO\((\w+),\s*(\d+)\)',body.split('#undef O')[0]):
            result.register('oleaut32.dll',name,Contract('stdcall',int(n),'oleaut32.cpp::o_'+name))
    return result


def bind_dx_shims(table, kit: Path):
    """Resolve non-null device handlers over matching placeholders in the pinned kit."""
    imports=(kit/'runtime/imports.cpp').read_text()
    if not re.search(r'if \(it != registry\(\).end\(\) && it->second.fn && !s.fn\)\s+continue;\s+registry\(\)\[k\] = s;',imports):
        raise ValueError('unknown null-shim precedence')
    dx=kit/'dx'
    startup=(dx/'dx.cpp').read_text().split('void dx_register_shims() {',1)[1].split('\n}',1)[0]
    exports=Registry()
    for unit,symbol in [('dinput','g_dinput_exports'),('waveout','shims')]:
        source=(dx/(unit+'.cpp')).read_text()
        register=source.split('void '+unit+'_register() {',1)[1].split('\n}',1)[0]
        if (unit+'_register();' not in startup or
                f'imports_register({symbol}, std::size({symbol}));' not in register):
            raise ValueError('unexpected device registration '+unit)
        body=source.split('const ImportShim '+symbol+'[] = {',1)[1].split('};',1)[0]
        if unit=='waveout':
            if '{"WINMM.dll", #name, n, fn}' not in source:
                raise ValueError('unknown waveform macro')
            rows=[('winmm.dll',*m) for m in re.findall(r'W\((waveOut\w+), (\d+), (\w+)\)',body)]
        else:
            rows=re.findall(r'\{"(DINPUT8?\.dll)", "(\w+)", (\d+), (\w+)\}',body)
        if not rows:
            raise ValueError('empty export table '+unit)
        for dll,name,n,fn in rows:
            exports.register(dll,name,Contract('stdcall',int(n),'../dx/'+unit+'.cpp::'+fn))
    for key,entry in exports.items():
        old=table.get(key)
        if old is not None:
            table.duplicates.add(key)
            table.chains.setdefault(key,[old]).append(entry)
            if (old.status!='stub' or old.words!=entry.words or old.convention!=entry.convention):
                table[key]=Contract('unknown',None,'multiple definitions',status='conflict')
                continue
        table[key]=entry


def shim_registry(sources):
    table = Registry()
    # Read literal ImportShim rows only. Conditional and generated rows require evidence.
    pattern = re.compile(r'^\s*\{\s*"([^"]+\.dll)",\s*"([^"]+)",\s*(\d+|ARGC_CDECL|ARGC_UNKNOWN),\s*(\w+(?:<\w*>)?)\s*\}', re.I | re.M)
    for source in sources:
        for dll, api, arg, fn in pattern.findall(source.read_text()):
            if re.fullmatch('ord[0-9]+', api):
                api = '#'+api[3:]
            cc = 'stdcall' if arg.isdigit() else 'cdecl' if arg == 'ARGC_CDECL' else 'unknown'
            contract = Contract(cc, int(arg) if arg.isdigit() else None,
                           source.name+'::'+fn, status='stub' if fn in ('nullptr','NULL','0') else 'unverified')
            key = dll.lower(), api
            if key in table:
                table.duplicates.add(key)
                table.chains.setdefault(key,[table[key]]).append(contract)
                if table[key] != contract:
                    table[key] = Contract('unknown', None, 'multiple definitions', status='conflict')
            else:
                table.register(dll, api, contract)
    return table


# x86 guest slots, including pointers. An ABI declaration never grants support.
def kernel_contracts():
    result = Registry()
    for name, words, returns, error in [
        ('GetLastError',0,'DWORD','preserve'), ('SetLastError',1,'void','set'),
        ('TlsAlloc',0,'DWORD','TLS_OUT_OF_INDEXES'), ('TlsGetValue',1,'pointer','zero/check LastError'),
        ('TlsSetValue',2,'BOOL','FALSE'), ('TlsFree',1,'BOOL','FALSE'),
        ('CreateEventA',4,'HANDLE','NULL'), ('CreateMutexA',3,'HANDLE','NULL'),
        ('CreateSemaphoreA',4,'HANDLE','NULL'), ('ReleaseSemaphore',3,'BOOL','FALSE'),
        ('ReleaseMutex',1,'BOOL','FALSE'), ('SetEvent',1,'BOOL','FALSE'), ('ResetEvent',1,'BOOL','FALSE'),
        ('WaitForSingleObject',2,'DWORD','WAIT_FAILED'), ('WaitForMultipleObjects',4,'DWORD','WAIT_FAILED'),
        ('CloseHandle',1,'BOOL','FALSE'), ('DuplicateHandle',7,'BOOL','FALSE'),
        ('GetFileSize',2,'DWORD','INVALID_FILE_SIZE/check LastError'), ('GetFileSizeEx',2,'BOOL','FALSE'),
        ('SetFilePointer',4,'DWORD','INVALID_SET_FILE_POINTER/check LastError'),
        ('SetEndOfFile',1,'BOOL','FALSE'),
        ('GetOverlappedResult',4,'BOOL','FALSE'), ('ReadFile',5,'BOOL','FALSE'), ('WriteFile',5,'BOOL','FALSE'),
        ('GetProcAddress',2,'pointer','NULL'), ('GetSystemTimeAsFileTime',1,'void','none'),
        ('GetProcessHeap',0,'HANDLE','none'),
        ('HeapAlloc',3,'pointer','NULL'), ('HeapFree',3,'BOOL','FALSE'),
        ('IsBadReadPtr',2,'BOOL','predicate'), ('IsBadWritePtr',2,'BOOL','predicate'),
        ('IsDBCSLeadByte',1,'BOOL','predicate'),
        ('VirtualAlloc',4,'pointer','NULL'), ('VirtualFree',3,'BOOL','FALSE')]:
        io = name in ('GetOverlappedResult','ReadFile','WriteFile','GetFileSize','GetFileSizeEx','SetFilePointer','SetEndOfFile')
        result.register('kernel32.dll',name,Contract('stdcall',words,'',returns,error,
                        name.startswith('WaitFor') or name in ('ReadFile','WriteFile','SetEndOfFile'),
                        browser='filesystem' if io else 'none'))
    for dll, name, words, returns in [
        ('ole32.dll','CoInitialize',1,'HRESULT'),('ole32.dll','CoInitializeEx',2,'HRESULT'),
        ('ole32.dll','CoUninitialize',0,'void'),('ole32.dll','CoCreateInstance',5,'HRESULT'),
        ('oleaut32.dll','VariantInit',1,'void'),('oleaut32.dll','VariantClear',1,'HRESULT'),
        ('oleaut32.dll','VariantCopy',2,'HRESULT'),('oleaut32.dll','VariantCopyInd',2,'HRESULT'),
        ('oleaut32.dll','VariantChangeType',4,'HRESULT'),('oleaut32.dll','SysAllocStringLen',2,'BSTR'),
        ('oleaut32.dll','SysFreeString',1,'void'),('oleaut32.dll','SysStringLen',1,'UINT')]:
        error={'HRESULT':'FAILED(hr)','BSTR':'NULL'}.get(returns,'none')
        result.register(dll,name,Contract('stdcall',words,'',returns,error,
                        None if name in ('CoCreateInstance','CoUninitialize','VariantClear','VariantCopy',
                                         'VariantCopyInd','VariantChangeType') else False))
    return result


def annotate(row, contracts):
    contract = contracts.get((row['dll'],row['api']))
    if contract is None:
        return
    if 'convention' in row and row['convention']!='unknown' and (
            row['convention']!=contract.convention or
            row.get('words') is not None and row['words']!=contract.words):
        row['status']='conflict'
        return
    row.update(convention=contract.convention,words=contract.words,argument_bits=[32]*(contract.words or 0),
               returns=contract.returns,error=contract.error,blocking=contract.blocking,
               thread=contract.thread,browser=contract.browser)


# DLL-scoped export aliases. Never infer an ordinal from an import library hint.
ORDINAL_NAMES={
    ('oleaut32.dll','#8'):'VariantInit', ('oleaut32.dll','#9'):'VariantClear',
    ('oleaut32.dll','#10'):'VariantCopy', ('oleaut32.dll','#11'):'VariantCopyInd',
    ('oleaut32.dll','#12'):'VariantChangeType', ('ws2_32.dll','#115'):'WSAStartup',
    ('dsound.dll','#1'):'DirectSoundCreate', ('dsound.dll','#2'):'DirectSoundEnumerateA',
    ('dsound.dll','#6'):'DirectSoundCaptureCreate', ('dsound.dll','#7'):'DirectSoundCaptureEnumerateA',
    ('dsound.dll','#9'):'GetDeviceID',
}


INTERLOCKED={'kernel32.dll!Interlocked'+op for op in
             ('Increment','Decrement','Exchange','ExchangeAdd','CompareExchange')}


def annotate_declaration(row, declarations):
    """Cross-check a candidate handler without overwriting conflicting evidence."""
    target=ORDINAL_NAMES.get((row['dll'],row['api']))
    identity=row['dll']+'!'+(target or row['api'])
    if target and identity not in declarations:
        raise ValueError('missing ordinal prototype '+identity)
    if identity in ('crypt32.dll!CryptProtectData','crypt32.dll!CryptUnprotectData'):
        description='LPCWSTR' if row['api']=='CryptProtectData' else 'LPWSTR *'
        params=['DATA_BLOB *',description,'DATA_BLOB *','PVOID',
                'CRYPTPROTECT_PROMPTSTRUCT *','DWORD','DATA_BLOB *']
        if identity not in declarations:
            raise ValueError('missing DATA_BLOB declaration '+identity)
        if (declarations[identity]!=['WINBOOL',params,[32]*7]
                or row.get('returns','unknown') not in ('WINBOOL','unknown')):
            row['status']='conflict'
            return
    if identity in INTERLOCKED and identity not in declarations:
        raise ValueError('missing XP interlocked declaration '+identity)
    library={'bf2openal.dll':'Emscripten OpenAL','zlib122.dll':'zlib 1.3.1'}.get(row['dll'])
    if identity not in declarations:
        if library:
            raise ValueError(f'missing {library} declaration '+identity)
        return
    result,params,widths,*offset=declarations[identity]
    if not result or len(params)!=len(widths) or any(n not in (32,64) for n in widths):
        raise ValueError('invalid MinGW signature '+identity)
    words=sum(widths)//32
    convention='stdcall'
    variadic=offset==['cdecl','...']
    if library:
        if offset!=['cdecl']:
            raise ValueError(f'invalid {library} convention '+identity)
        registered=row.get('returns','unknown')
        if registered!='unknown' and registered.replace(' *','*')!=result.replace(' *','*'):
            row['status']='conflict'
            return
        convention='cdecl'
        offset=[]
    elif variadic:
        if not params or row['dll'] not in ('msvcrt.dll','msvcr71.dll','user32.dll'):
            raise ValueError('invalid variadic declaration '+identity)
        convention='cdecl'
        offset=[]
    elif offset==['cdecl'] and row['dll'] in ('msvcrt.dll','msvcr71.dll'):
        convention='cdecl'
        offset=[]
    source=library or 'MinGW'
    if identity in INTERLOCKED:
        if (offset or result!='LONG' or params!=['volatile LONG *']+['LONG']*(len(params)-1)
                or widths!=[32]*len(params) or row.get('returns','unknown') not in ('LONG','unknown')):
            row['status']='conflict'
            return
        source='XP export + MinGW intrinsic'
    row['declaration']=f'{source} i686 {convention}/{words}'
    if target:
        row['declaration']+=' via '+target
        if offset or convention!='stdcall' or row.get('returns','unknown') not in ('unknown',result):
            row['status']='conflict'
            return
    if variadic:
        row['declaration']+='+...'
        words=None
    if offset:
        receiver=row['api'].partition('::')[0].lower() if '::' in row['api'] else row['dll']
        if (len(offset)!=1 or type(offset[0]) is not int or offset[0]<0 or not params
                or params[0].lower()!=receiver+' *' or widths[0]!=32):
            raise ValueError('invalid COM slot or receiver '+identity)
        row['declaration']+=f' slot {offset[0]}'
    if row.get('convention','unknown') not in ('unknown',convention) or row.get('words') not in (None,words):
        row['status']='conflict'
        return
    row.update(convention=convention,words=words,argument_bits=widths)
    if row.get('returns','unknown')=='unknown':
        row['returns']=result


# Newly observed methods need a separate review for guest waits and callbacks.
_MAPLE_REVIEWED={
    'd3d8.dll':set("""AddRef Release CheckDeviceFormat CreateDevice EnumAdapterModes
        GetAdapterDisplayMode GetAdapterModeCount BeginScene Clear CreateTexture
        CreateVertexBuffer DrawPrimitiveUP EndScene GetDeviceCaps GetDirect3D
        GetDisplayMode Present SetRenderState SetTexture SetTextureStageState
        SetTransform SetVertexShader TestCooperativeLevel LockRect UnlockRect
        AddDirtyRect GetSurfaceLevel""".split()),
    'dsound.dll':set("""AddRef Release CreateSoundBuffer Initialize SetCooperativeLevel
        GetCaps GetCurrentPosition GetFormat GetStatus GetVolume Lock Play QueryInterface
        Restore SetCurrentPosition SetFormat SetVolume Stop Unlock SetNotificationPositions""".split()),
    'dinput8.dll':{'Release'},
}


def annotate_maple_method(row,source):
    """Only for dispatch entries cross-checked by maple_com.check."""
    dll,api=row['dll'],row['api']
    path,owner,browser={
        'd3d8.dll':('build/wasm/generated/s4_d3d8.cpp','IDirect3D','WebGPU'),
        'dsound.dll':('build/wasm/generated/s4_dsound.cpp','IDirectSound','audio'),
        'dinput8.dll':('dx/dinput.cpp','IDirectInput8A','input'),
    }[dll]
    unit,_,entry=source.partition('::')
    valid=(row.get('project')=='ReMaple' and row.get('convention')=='stdcall'
           and row.get('status')!='conflict' and unit==path)
    receiver,sep,method=api.partition('::')
    if sep:
        slot=re.fullmatch(r'\w+\[(\d+)\]=\w+',entry)
        valid=(valid and receiver.startswith(owner) and method in _MAPLE_REVIEWED[dll]
               and slot and row.get('declaration','').endswith(' slot '+slot[1]))
        result=('ULONG' if method in ('AddRef','Release') else
                'UINT' if method=='GetAdapterModeCount' else 'HRESULT')
        if method=='AddRef':
            browser='none'
    else:
        result='IDirect3D8 *' if api=='Direct3DCreate8' else 'HRESULT'
        valid=valid and (dll,api,entry) in {
            ('d3d8.dll','Direct3DCreate8','D8_Create'),
            ('dsound.dll','DirectSoundCreate','DirectSoundCreate')}
    if not valid or row.get('returns')!=result:
        raise ValueError('unverified ReMaple dispatch '+dll+'!'+api)
    # Tile flushes can collect earlier GPU work via Atomics.wait in the worker.
    # Sound notification setup stores events, the waiter runs separately.
    wait=dll=='d3d8.dll' and method in ('Clear','DrawPrimitiveUP','LockRect','Present')
    failure={'HRESULT':'FAILED(hr)','IDirect3D8 *':'NULL'}.get(result,'none')
    row.update(candidate=source,thread='guest',browser=browser,blocking=wait,error=failure)


def annotate_bf_method(row,source):
    """Attach host semantics only after bf_com verified the receiver, slot and ABI."""
    dll,api=row['dll'],row['api']
    if (row.get('project')!='ReBF2' or row.get('convention')!='stdcall'
            or ' slot ' not in row.get('declaration','') or row.get('status')=='conflict'):
        raise ValueError('unverified COM method '+dll+'!'+api)
    if dll.startswith('idirectinput'):
        browser='input'
    elif dll.startswith('idirect3d'):
        browser='WebGPU'
    elif dll.startswith('idxdiag'):
        browser='none'
    else:
        raise ValueError('unknown COM owner '+dll)
    if source!=('web/input.mjs' if browser=='input' else 'web/d3d9.mjs'):
        raise ValueError('wrong COM handler '+source)
    # The guest can be suspended on readback, presentation, or a query.
    # Callback duration depends on the guest enumerator.
    wait=api in ('GetData','GetRenderTargetData','Present','LockRect')
    if api=='EnumDevices':
        wait=None
    row.update(candidate=source,thread='guest',browser=browser,blocking=wait,
               error='FAILED(hr)' if row['returns']=='HRESULT' else 'none')


def startup_contracts():
    """Declaration evidence for x86 guest calls. COM counts include the object pointer."""
    table=kernel_contracts()

    def group(dll,returns,failure,names,*,cc='stdcall',browser='none',blocking=False):
        for token in names.split():
            api,width=token.rsplit(':',1)
            words=None if width=='...' else int(width)
            table.register(dll,api,Contract(cc,words,'',returns,failure,blocking,browser=browser))

    k='kernel32.dll'
    group(k,'void','none','ExitThread:1 ExitProcess:1',blocking=None)
    group('msvcr80.dll','void','none','__recomp_crt_thread:1',blocking=True)
    group('v083.dll','DWORD','none','IntroPreload:1',blocking=True,browser='filesystem')
    group(k,'HANDLE','NULL','CreateThread:6 OpenProcess:3')
    group(k,'BOOL','FALSE','GetExitCodeThread:2 TerminateThread:2 SetThreadPriority:2 GetProcessAffinityMask:3 SetProcessAffinityMask:2')
    group(k,'BOOL','FALSE','GetVersionExA:1 SetConsoleCtrlHandler:2 VirtualLock:2')
    group(k,'BOOL','FALSE','FreeLibrary:1',blocking=None)
    group(k,'BOOL','none','IsProcessorFeaturePresent:1')
    group(k,'UINT','zero','GetConsoleCP:0 GetConsoleOutputCP:0')
    group(k,'DWORD','zero','GetModuleFileNameA:3')
    group(k,'void','none','GetSystemInfo:1')
    group(k,'HANDLE','INVALID_HANDLE_VALUE','FindFirstChangeNotificationA:3',browser='filesystem',blocking=None)
    group(k,'BOOL','FALSE','SetFileTime:4 FindNextChangeNotification:1 FindCloseChangeNotification:1',browser='filesystem',blocking=False)
    group(k,'BOOL','FALSE','CopyFileA:3 CopyFileW:3 MoveFileA:2 MoveFileW:2 DeleteFileA:1 DeleteFileW:1',
          browser='filesystem',blocking=None)
    group(k,'BOOL','FALSE','GetFileAttributesExA:3 GetFileAttributesExW:3 CreateDirectoryW:2 CreateDirectoryA:2 FindClose:1 FindNextFileW:2 FindNextFileA:2',
          browser='filesystem',blocking=None)
    group(k,'HANDLE','INVALID_HANDLE_VALUE','CreateFileW:7 CreateFileA:7 FindFirstFileW:2 FindFirstFileA:2',
          browser='filesystem',blocking=None)
    group(k,'void','none','DeleteCriticalSection:1 InitializeCriticalSection:1 LeaveCriticalSection:1 GetStartupInfoA:1 GlobalMemoryStatus:1')
    group(k,'void','none','EnterCriticalSection:1 Sleep:1',blocking=True)
    group(k,'BOOL','FALSE','DisableThreadLibraryCalls:1 GetThreadTimes:5 GetProcessTimes:5 SetProcessWorkingSetSize:3')
    group(k,'BOOL','FALSE','FileTimeToSystemTime:2 SystemTimeToFileTime:2')
    group(k,'BOOL','FALSE','SystemTimeToTzSpecificLocalTime:3 FileTimeToLocalFileTime:2',browser='clock')
    group(k,'LONG','none','CompareFileTime:2')
    group(k,'void','none','GetLocalTime:1 GetSystemTime:1',browser='clock')
    group(k,'int','zero','GetDateFormatA:6 GetTimeFormatA:6',browser='clock')
    group(k,'BOOL','FALSE','QueryPerformanceCounter:1 QueryPerformanceFrequency:1',browser='clock')
    group(k,'DWORD','0','GetCurrentDirectoryW:2 GetCurrentDirectoryA:2 GetFullPathNameA:4')
    group(k,'UINT','0','GetSystemDirectoryA:2 GetWindowsDirectoryA:2')
    group(k,'DWORD','none','GetCurrentProcessId:0 GetCurrentThreadId:0')
    group(k,'DWORD','none','GetTickCount:0',browser='clock')
    group(k,'HANDLE','none','GetCurrentProcess:0 GetCurrentThread:0')
    group(k,'HMODULE','NULL','GetModuleHandleA:1 GetModuleHandleW:1')
    group(k,'HMODULE','NULL','LoadLibraryA:1 LoadLibraryW:1 LoadLibraryExA:3 LoadLibraryExW:3',blocking=None)
    group(k,'LONG','none','InterlockedDecrement:1 InterlockedIncrement:1 InterlockedExchange:2 InterlockedExchangeAdd:2 InterlockedCompareExchange:3')
    group(k,'int','0','MultiByteToWideChar:6 WideCharToMultiByte:8')
    group('winmm.dll','MMRESULT','nonzero',
          'waveOutGetDevCapsA:3 auxGetDevCapsA:3 auxGetVolume:2 auxSetVolume:2 '
          'waveInOpen:6 waveInPrepareHeader:3 waveInUnprepareHeader:3 waveInAddBuffer:3 '
          'waveInClose:1 waveInStart:1 waveInReset:1',browser='audio')
    group('winmm.dll','MMRESULT','nonzero','mixerOpen:5 mixerClose:1 mixerGetDevCapsA:3 mixerGetLineControlsA:3 mixerGetLineInfoA:3 mixerGetControlDetailsA:3 mixerSetControlDetails:3 waveOutGetID:2',browser='audio',blocking=None)
    ws='ws2_32.dll'
    group(ws,'int','SOCKET_ERROR','gethostname:2',browser='network')
    group(ws,'int','none','__WSAFDIsSet:2')
    group(ws,'unsigned long','INADDR_NONE','inet_addr:1')
    group(ws,'char *','NULL','inet_ntoa:1')
    group(ws,'SOCKET','INVALID_SOCKET','socket:3 WSASocketW:6',browser='network')
    group(ws,'SOCKET','INVALID_SOCKET','accept:3',browser='network',blocking=True)
    group(ws,'int','SOCKET_ERROR','bind:3 getsockname:3 getsockopt:5 ioctlsocket:3 listen:2 setsockopt:5 shutdown:2 WSAAsyncSelect:4 WSAEventSelect:3 WSAEnumNetworkEvents:3',browser='network')
    group(ws,'int','SOCKET_ERROR','connect:3 closesocket:1 recv:4 recvfrom:6 select:5 send:4 sendto:6 WSAConnect:7 WSASend:7',browser='network',blocking=True)
    group(ws,'int','nonzero','WSAStartup:2 #115:2',browser='network',blocking=None)
    group(ws,'int','SOCKET_ERROR','WSACleanup:0',browser='network',blocking=None)
    group(ws,'int','none','WSAGetLastError:0')
    group(ws,'void','none','WSASetLastError:1')
    group(ws,'u_long','none','htonl:1 ntohl:1')
    group(ws,'u_short','none','htons:1 ntohs:1')
    group(ws,'pointer','NULL','gethostbyaddr:3 gethostbyname:1 getservbyname:2 getservbyport:2',browser='network',blocking=True)
    group('advapi32.dll','LSTATUS','nonzero','RegCreateKeyExA:9 RegSetValueExA:6 RegOpenKeyA:3 RegOpenKeyW:3 RegOpenKeyExA:5 RegOpenKeyExW:5 RegCloseKey:1 RegQueryValueExA:6 RegQueryValueExW:6')
    group('shell32.dll','HRESULT','FAILED(hr)','SHGetFolderPathW:5 SHGetFolderPathA:5',browser='filesystem')
    group('gdi32.dll','HBRUSH','NULL','CreateSolidBrush:1')
    group('user32.dll','int','none','GetSystemMetrics:1')
    group('user32.dll','int','0','LoadStringA:4')
    group('user32.dll','LRESULT','message-specific','DispatchMessageA:1 DefWindowProcA:4',browser='window',blocking=None)
    group('user32.dll','BOOL','no message','PeekMessageA:5',browser='window',blocking=None)
    group('user32.dll','BOOL','not translated','TranslateMessage:1',browser='window')
    group('user32.dll','BOOL','FALSE','EnumDisplaySettingsA:3 SetWindowPos:7',browser='window',blocking=None)
    group('user32.dll','BOOL','FALSE','InflateRect:3')
    group('user32.dll','HWND','NULL','GetFocus:0 GetForegroundWindow:0',browser='window')
    group('user32.dll','HCURSOR','NULL','LoadCursorFromFileA:1',browser='filesystem',blocking=None)
    group('user32.dll','HANDLE','NULL','LoadImageA:6',browser='window',blocking=None)
    group('user32.dll','SHORT','none','GetAsyncKeyState:1 GetKeyState:1',browser='input')
    group('user32.dll','HKL','none','GetKeyboardLayout:1',browser='input')
    group('user32.dll','BOOL','FALSE','GetKeyboardState:1',browser='input')
    group('user32.dll','UINT','zero','MapVirtualKeyExA:3',browser='input')
    group('user32.dll','int','no translation','ToAsciiEx:6',browser='input')
    group('user32.dll','int','none','ShowCursor:1',browser='input')
    group('user32.dll','HCURSOR','previous cursor','SetCursor:1',browser='input')
    group('user32.dll','pointer','NULL','CreateWindowExA:12 CreateWindowExW:12 LoadCursorA:2 LoadIconA:2',blocking=None,browser='window')
    group('user32.dll','ATOM','0','RegisterClassExA:1 RegisterClassExW:1',browser='window')
    group('user32.dll','BOOL','FALSE','SetForegroundWindow:1 SystemParametersInfoA:4 UpdateWindow:1',browser='window',blocking=None)
    group('user32.dll','BOOL','previous visibility','ShowWindow:2',browser='window',blocking=None)
    group('user32.dll','int','unknown','wsprintfA:... wsprintfW:...',cc='cdecl')
    group('ole32.dll','int','0','StringFromGUID2:3')
    group('psapi.dll','WINBOOL','FALSE','EnumProcesses:3 GetProcessMemoryInfo:3 GetPerformanceInfo:2')
    group('dbghelp.dll','WINBOOL','FALSE','EnumerateLoadedModules:3',blocking=None)
    group('dinput8.dll','HRESULT','FAILED(hr)','DirectInput8Create:5',browser='input')
    group('dsound.dll','HRESULT','FAILED(hr)','#1:3 #2:2 #6:3 #7:2 #9:2',browser='audio',blocking=None)
    def audio(result,error,names):
        group('bf2openal.dll',result,error,names,cc='cdecl',browser='audio')
    audio('void','alGetError','alListenerf:2 alListenerfv:2 alListener3f:4 alGetListenerfv:2 '
          'alGenSources:2 alDeleteSources:2 alSourcei:3 alSourcef:3 alSourcefv:3 alGetSourcei:3 '
          'alGetSourcef:3 alGetSourcefv:3 alSourcePlay:1 alSourceStop:1 alSourceRewind:1 '
          'alGenBuffers:2 alDeleteBuffers:2 alBufferData:5 alGetBufferi:3 alSourceUnqueueBuffers:3 '
          'alSourceQueueBuffers:3 alDopplerFactor:1 alDistanceModel:1')
    audio('ALint','alGetError','alGetInteger:1')
    audio('ALenum','none','alGetError:0')
    audio('ALenum','alGetError','alGetEnumValue:1')
    audio('ALboolean','alGetError','alIsExtensionPresent:1')
    audio('const ALchar*','NULL','alGetString:1')
    audio('void*','NULL','alGetProcAddress:1')
    audio('ALCcontext*','NULL','alcCreateContext:2')
    audio('ALCdevice*','NULL','alcOpenDevice:1')
    audio('ALCboolean','FALSE','alcMakeContextCurrent:1 alcCloseDevice:1')
    audio('ALCboolean','alcGetError','alcIsExtensionPresent:2')
    audio('ALCenum','none','alcGetError:1')
    audio('const ALCchar*','NULL','alcGetString:2')
    audio('void','alcGetError','alcDestroyContext:1 alcGetIntegerv:4')
    group('zlib122.dll','int','zlib status','inflate:2 inflateEnd:1 inflateInit2_:4 deflate:2 '
          'deflateEnd:1 deflateInit2_:8 deflateInit_:4',cc='cdecl',browser='wasm')
    group('zlib122.dll','uLong','none','adler32:3 crc32:3',cc='cdecl',browser='wasm')
    group('binkw32.dll','void','BinkGetError','_BinkNextFrame@4:1 _BinkGetSummary@8:2',browser='video')
    group('binkw32.dll','int','zero and BinkGetError',
          '_BinkCopyToBuffer@28:7 _BinkDoFrame@4:1 _BinkPause@8:2 _BinkWait@4:1',browser='video')
    group('binkw32.dll','pointer','NULL','_BinkOpenDirectSound@4:1',browser='audio')
    group('binkw32.dll','void','none','_BinkClose@4:1',browser='video')
    group('binkw32.dll','pointer','NULL','_BinkOpen@8:2',browser='video',blocking=None)
    group('binkw32.dll','int','zero','_BinkSetSoundSystem@8:2',browser='audio',blocking=None)
    group('d3d9.dll','pointer','NULL','Direct3DCreate9:1',browser='WebGPU')
    group('idirect3d9','UINT','none','GetAdapterCount:1',browser='WebGPU')
    group('idirect3d9','HRESULT','FAILED(hr)','GetAdapterIdentifier:4 GetAdapterDisplayMode:3 CheckDeviceType:6 CreateDevice:7',
          browser='WebGPU',blocking=None)
    group('idxdiagcontainer','HRESULT','FAILED(hr)','EnumChildContainerNames:4 GetChildContainer:3 GetNumberOfChildContainers:2 GetProp:3')
    group('idxdiagprovider','HRESULT','FAILED(hr)','GetRootContainer:2 Initialize:2')
    for dll in ['idxdiagcontainer','idxdiagprovider','idirect3d9']:
        group(dll,'ULONG','none','Release:1 AddRef:1')
    for dll in ['msvcr71.dll','msvcr80.dll','msvcrt.dll']:
        def crt(returns,failure,names,**kw):
            group(dll,returns,failure,names,cc='cdecl',**kw)
        if dll=='msvcr80.dll':
            crt('void','none','??_V@YAXPAX@Z:1')
        crt('void','none','free:1 _initterm:2 __set_app_type:1 ??3@YAXPAX@Z:1')
        if dll=='msvcr71.dll':
            crt('long long','errno','_atoi64:1 _wtoi64:1')
            crt('int','none','abs:1 isgraph:1 isprint:1 ispunct:1 iscntrl:1')
            crt('wint_t','none','towlower:1 towupper:1')
            crt('double','errno','log10:2 sinh:2 cosh:2 tanh:2 _hypot:4')
            crt('void','none','perror:1')
            crt('int','zero','__crtCompareStringA:7 __crtCompareStringW:7 __crtLCMapStringA:8 __crtLCMapStringW:7 __crtGetStringTypeW:6')
            crt('char *','NULL','_Getdays:0 _Getmonths:0 strerror:1')
            crt('size_t','zero','strftime:4 _Strftime:5',browser='clock')
            crt('struct tm *','NULL','gmtime:1',browser='clock')
            crt('char *','NULL','asctime:1 ctime:1',browser='clock')
            crt('time_t','-1','mktime:1',browser='clock')
            crt('intptr_t','-1','_get_osfhandle:1',browser='filesystem')
            crt('long','-1','_lseek:3',browser='filesystem')
            crt('long long','-1','_lseeki64:4',browser='filesystem')
            crt('int','nonzero','fgetpos:2 fsetpos:2 _mkdir:1 _chdir:1 _chmod:2',browser='filesystem')
            crt('int','nonzero','remove:1 rename:2',browser='filesystem',blocking=True)
            crt('wint_t','WEOF','fgetwc:1 ungetwc:2',browser='filesystem',blocking=True)
            crt('wint_t','WEOF','fputwc:2',browser='filesystem')
            crt('double','IEEE result, errno unverified','atan2:4 pow:4 fmod:4')
            crt('clock_t','-1','clock:0',browser='clock')
            crt('void','none','rewind:1',browser='filesystem')
            crt('int','EOF','fgetc:1 fputc:2 putc:2',browser='filesystem',blocking=None)
            crt('char *','NULL','fgets:3',browser='filesystem',blocking=True)
        if dll in ('msvcr71.dll','msvcrt.dll'):
            crt('FILE*','NULL','_wfopen:2',browser='filesystem',blocking=True)
        if dll=='msvcrt.dll':
            crt('int','none','iswalpha:1 iswdigit:1 iswspace:1 iswpunct:1')
            crt('pointer','NULL','_ultoa:3')
            crt('char *','NULL','_tempnam:2',browser='filesystem')
        crt('pointer','NULL','malloc:1 calloc:2 _onexit:1 __dllonexit:3 setlocale:2')
        crt('pointer','none','memcpy:3 memmove:3 memset:3 strncpy:3 _errno:0 localeconv:0 __iob_func:0 __p__commode:0 __p__fmode:0 __pctype_func:0')
        crt('pointer','NULL if absent','memchr:3 strrchr:2 strstr:2')
        crt('size_t','none','strlen:1 wcslen:1 strspn:2 strcspn:2')
        crt('size_t','-1','mbstowcs:3 wcstombs:3')
        crt('int','errno','atoi:1')
        crt('int','none','_wtoi:1 isalnum:1 isalpha:1 isspace:1 tolower:1 toupper:1 _ismbblead:1 _stricmp:2 _strnicmp:3 _wcsicmp:2 memcmp:3')
        crt('unsigned','none','_controlfp:2 _lrotl:2 _lrotr:2')
        crt('int','negative','sprintf:... _vsnprintf:4')
        crt('int','nonzero','__getmainargs:5')
        crt('long','errno','strtol:3')
        crt('long long','errno','_strtoi64:3')
        crt('unsigned long long','errno','_strtoui64:3')
        crt('unsigned long','errno','strtoul:3')
        crt('double','errno','strtod:2')
        crt('time_t','-1','time:1',browser='clock')
        crt('void','errno','_ftime:1',browser='clock')
        crt('pointer','NULL','_strdate:1 _strtime:1',browser='clock')
        crt('struct tm *','NULL','localtime:1',browser='clock')
        crt('int','none','isdigit:1 isxdigit:1 isupper:1 islower:1 strcmp:2 strncmp:3 wcscmp:2 _strcmpi:2')
        crt('pointer','NULL if absent','strchr:2 strtok:2 getenv:1')
        crt('pointer','none','strcpy:2 strcat:2 _strlwr:1 _strupr:1 _itoa:3 _gcvt:4')
        crt('pointer','NULL','_strdup:1 realloc:2')
        crt('pointer','NULL','_getcwd:2',browser='filesystem')
        crt('void','none','_splitpath:5 srand:1')
        crt('int','none','rand:0 _getpid:0 _finite:2 _fpclass:2 _isnan:2')
        crt('pointer','SIG_ERR','signal:2')
        crt('int','negative','vsprintf:3 _vsnwprintf:4')
        crt('long','errno','atol:1')
        crt('double','errno','atof:1 ldexp:3 sqrt:2 exp:2 log:2 acos:2 asin:2 cos:2 sin:2 tan:2')
        crt('double','none','frexp:3 modf:3 floor:2 ceil:2 atan:2 fabs:2')
        if dll!='msvcr80.dll':
            crt('double','none','difftime:2')
        crt('void','none','_tzset:0',browser='clock')
        crt('int','-1','_fileno:1',browser='filesystem')
        crt('int','zero/check errno','_isatty:1',browser='filesystem')
        crt('void','none','clearerr:1',browser='filesystem')
        crt('int','EOF','fputs:2 fclose:1 fflush:1 getc:1 ungetc:2',browser='filesystem',blocking=None)
        crt('size_t','short count','fwrite:4',browser='filesystem',blocking=True)
        crt('FILE*','NULL','fopen:2',browser='filesystem',blocking=True)
        crt('size_t','short count','fread:4',browser='filesystem',blocking=True)
        crt('int','nonzero','fseek:3',browser='filesystem',blocking=True)
        crt('long','-1','ftell:1',browser='filesystem')
    return table


BF_MATH_CALLBACKS='sqrt exp log log10 acos asin cos sin tan sinh cosh _hypot pow fmod'


def bf_contracts():
    """ReBF2 dispatcher contracts. Stack words exclude ECX and x87 operands."""
    table=startup_contracts()
    # ReBF2 keeps handle metadata and window state in memory. The profile
    # writer sets saving, awaited by the dispatch loop. Asset byte reads
    # can wait on the archive worker. Do not apply these to ReMaple.
    def waits(dll,names,value):
        for name in names.split():
            key=dll+'.dll',name
            table[key]=replace(table[key],blocking=value)
    waits('msvcr71',BF_MATH_CALLBACKS,None)
    for api in ('pow','fmod'):
        key='msvcr71.dll',api
        table[key]=replace(table[key],error='errno or guest math handler')
    waits('kernel32','CreateDirectoryW CreateFileW FindClose FindFirstChangeNotificationA '
          'FindFirstFileA FindFirstFileW FindNextFileW',False)
    # The offline factory only allocates an IDxDiagProvider. Apartment
    # state, variant storage and the diagnostic object map are local.
    for lib,names in [('ole32.dll','CoCreateInstance CoInitialize CoUninitialize'),
                      ('oleaut32.dll','VariantInit VariantClear')]:
        for name in names.split():
            table[lib,name]=replace(table[lib,name],blocking=False,browser='none')
    waits('user32','CreateWindowExA DefWindowProcA EnumDisplaySettingsA LoadCursorA LoadCursorFromFileA '
          'LoadIconA LoadImageA PeekMessageA SetForegroundWindow SetWindowPos ShowWindow '
          'SystemParametersInfoA UpdateWindow',False)
    waits('ws2_32','WSAStartup WSACleanup connect send accept',False)
    # The legacy import table uses the same in-process socket dispatcher.
    for name in ('WSAStartup WSACleanup WSAGetLastError __WSAFDIsSet socket closesocket bind '
                 'send sendto recv recvfrom select getsockname getsockopt setsockopt ioctlsocket '
                 'connect shutdown accept listen gethostname gethostbyname htonl htons ntohl ntohs '
                 'inet_addr inet_ntoa').split():
        table.register('wsock32.dll',name,table.resolve('ws2_32.dll',name))
    for name,words,returns in [('getpeername',3,'int'),('gethostbyaddr',3,'struct hostent *'),
                               ('getprotobyname',1,'struct protoent *'),('getservbyname',2,'struct servent *'),
                               ('getservbyport',2,'struct servent *')]:
        table.register('wsock32.dll',name,Contract('stdcall',words,'web/offline.mjs',returns,
                       'SOCKET_ERROR' if name=='getpeername' else 'NULL',False,browser='network'))
    waits('kernel32','ExitProcess',False)
    waits('dsound','#1 #6 #7 #9',False)
    waits('kernel32','CreateDirectoryA CreateFileA FindNextFileA',False)
    # A profile mutation may schedule a persistent write awaited by execute().
    waits('kernel32','CopyFileW DeleteFileA DeleteFileW MoveFileA MoveFileW',True)
    waits('winmm','mixerOpen mixerClose mixerGetDevCapsA mixerGetLineControlsA mixerGetLineInfoA '
          'mixerGetControlDetailsA mixerSetControlDetails',False)
    waits('binkw32','_BinkOpen@8 _BinkSetSoundSystem@8',False)
    waits('msvcr71','fclose fflush getc fgetc ungetc',True)
    waits('msvcrt','fclose',True)
    waits('msvcr71','fputs fputc putc',False)
    def add(dll,api,cc,words,result,error='unknown',browser='none',blocking=False):
        table.register(dll,api,Contract(cc,words,'web/boot.mjs',result,error,blocking,browser=browser))

    for api,n,result,failure,wait in [
            ('_beginthread',3,'uintptr_t','-1 and errno',False),
            ('_beginthreadex',6,'uintptr_t','zero and errno',False),
            ('_endthread',0,'void','worker exit',False),
            ('_lock',1,'void','none',True),('_unlock',1,'void','EPERM',False),
            ('abort',0,'void','process exit',False),('_exit',1,'void','process exit',False),
            ('_c_exit',0,'void','none',False),('_cexit',0,'void','none',None),
            ('exit',1,'void','process exit',None)]:
        add('msvcr71.dll',api,'cdecl',n,result,failure,
            browser='filesystem' if api in ('exit','_cexit') else 'none',blocking=wait)
    add('msvcrt.dll','exit','cdecl',1,'void','process exit','filesystem',True)
    for api in ('CryptProtectData','CryptUnprotectData'):
        add('crypt32.dll',api,'stdcall',7,'WINBOOL','FALSE','webcrypto',True)
    add('kernel32.dll','UnhandledExceptionFilter','stdcall',1,'LONG','exception disposition',blocking=None)
    for api in ('_XcptFilter','__CppXcptFilter'):
        add('msvcr71.dll',api,'cdecl',2,'int','exception disposition',blocking=None)
    add('msvcr71.dll','_local_unwind2','cdecl',2,'void','invalid scope aborts',blocking=None)
    add('msvcr71.dll','_CxxThrowException','stdcall',2,'void','nonlocal transfer or exit',blocking=None)
    for lib in ('msvcr71.dll','msvcrt.dll'):
        for api in ('_except_handler3','__CxxFrameHandler'):
            add(lib,api,'cdecl',4,'int','exception disposition or fatal unwind error',blocking=None)
    add('kernel32.dll','IsBadCodePtr','stdcall',1,'WINBOOL','nonzero')
    add('psapi.dll','EmptyWorkingSet','stdcall',1,'WINBOOL','FALSE')
    add('dbghelp.dll','MiniDumpWriteDump','stdcall',7,'WINBOOL','FALSE, HRESULT in LastError',browser='filesystem')
    add('msvcr71.dll','_Gettnames','cdecl',0,'void *','NULL')
    add('msvcr71.dll','__setusermatherr','cdecl',1,'void','none')
    add('msvcr71.dll','_assert','cdecl',3,'void','process exit')
    add('msvcr71.dll','__security_error_handler','cdecl',2,'void','process exit')
    add('msvcr71.dll','_amsg_exit','cdecl',1,'void','process exit')
    for dll in ('msvcr71.dll','msvcrt.dll'):
        add(dll,'?terminate@@YAXXZ','cdecl',0,'void','process exit')
        add(dll,'_purecall','cdecl',0,'int','process exit')

    for api,words,result in [('FindResourceA',3,'HRSRC'),('FindResourceW',3,'HRSRC'),
                             ('LoadResource',2,'HGLOBAL'),('LockResource',1,'LPVOID'),
                             ('SizeofResource',2,'DWORD'),('FreeResource',1,'BOOL')]:
        error='always FALSE (image-backed)' if api=='FreeResource' else 'zero'
        add('kernel32.dll',api,'stdcall',words,result,error)
    for api in ('printf','fprintf','vfprintf','swprintf'):
        add('msvcr71.dll',api,'cdecl',3 if api=='vfprintf' else None,'int','negative',
            'filesystem' if api in ('fprintf','vfprintf') else 'none')
    add('kernel32.dll','GetExitCodeProcess','stdcall',2,'BOOL','FALSE')
    add('kernel32.dll','TerminateProcess','stdcall',2,'BOOL','FALSE or nonlocal exit')
    add('user32.dll','MessageBoxA','stdcall',4,'int','zero','window')
    add('kernel32.dll','CompareStringA','stdcall',6,'int','zero')
    add('kernel32.dll','GetLocaleInfoA','stdcall',4,'int','zero')
    for api,words in [('AllocConsole',0),('FreeConsole',0),('SetConsoleMode',2),
                      ('SetConsoleCursorPosition',2),('SetConsoleScreenBufferSize',2),
                      ('SetConsoleTitleA',1),('SetConsoleWindowInfo',3),('WriteConsoleOutputCharacterA',5)]:
        add('kernel32.dll',api,'stdcall',words,'BOOL','FALSE')
    add('kernel32.dll','ReadConsoleInputA','stdcall',4,'BOOL','FALSE','input',True)
    for api,words,result,error in [('CreateFileMappingA',6,'HANDLE','NULL'),
                                   ('MapViewOfFile',5,'LPVOID','NULL'),('UnmapViewOfFile',1,'BOOL','FALSE')]:
        add('kernel32.dll',api,'stdcall',words,result,error,browser='filesystem',blocking=api=='MapViewOfFile')
    for api,words,result,error in [
        ('DestroyWindow',1,'BOOL','FALSE'),('SetFocus',1,'HWND','NULL or no prior focus'),
        ('GetDesktopWindow',0,'HWND','none'),('GetWindowInfo',2,'BOOL','FALSE'),
        ('SetWindowLongA',3,'LONG','zero or prior zero field'),('SendInput',3,'UINT','zero'),
        ('PostQuitMessage',1,'void','none')]:
        add('user32.dll',api,'stdcall',words,result,error,browser='window')
    for api,words,result,error in [
        ('FormatMessageA',7,'DWORD','zero'),('GetStdHandle',1,'HANDLE','INVALID_HANDLE_VALUE or NULL if detached'),
        ('IsDebuggerPresent',0,'BOOL','none'),('LocalFree',1,'HLOCAL','input handle'),
        ('OutputDebugStringA',1,'void','none'),('SetPriorityClass',2,'BOOL','FALSE'),
        ('SetUnhandledExceptionFilter',1,'LPTOP_LEVEL_EXCEPTION_FILTER','none')]:
        add('kernel32.dll',api,'stdcall',words,result,error)
    for api,words,result,error in [
        ('GlobalAlloc',2,'HGLOBAL','NULL'),('GlobalLock',1,'LPVOID','NULL'),
        ('GlobalUnlock',1,'BOOL','FALSE with nonzero LastError'),('GlobalFree',1,'HGLOBAL','input handle')]:
        add('kernel32.dll',api,'stdcall',words,result,error)
    for api,words in [('OpenClipboard',1),('CloseClipboard',0),('EmptyClipboard',0),('IsClipboardFormatAvailable',1)]:
        add('user32.dll',api,'stdcall',words,'BOOL','FALSE')
    for api,words in [('SetClipboardData',2),('GetClipboardData',1)]:
        add('user32.dll',api,'stdcall',words,'HANDLE','NULL')
    for api in ('GetTempFileNameA','GetTempFileNameW'):
        add('kernel32.dll',api,'stdcall',4,'UINT','zero','filesystem')
    for name,n in [('OpenProcessToken',3),('LookupPrivilegeValueA',3),('AdjustTokenPrivileges',6)]:
        add('advapi32.dll',name,'stdcall',n,'WINBOOL','FALSE or ERROR_NOT_ALL_ASSIGNED' if n==6 else 'FALSE')
    for api,n in [('AVIFileOpenA',4),('AVIFileCreateStreamA',3),('AVIMakeCompressedStream',4),
                  ('AVIStreamSetFormat',4),('AVIStreamWrite',8)]:
        add('avifil32.dll',api,'stdcall',n,'HRESULT','failed HRESULT','filesystem')
    for api in ('AVIFileInit','AVIFileExit'):
        add('avifil32.dll',api,'stdcall',0,'void','none')
    add('avifil32.dll','AVISaveOptions','stdcall',5,'INT_PTR','zero')
    add('kernel32.dll','CreateProcessA','stdcall',10,'WINBOOL','FALSE')
    add('shell32.dll','ShellExecuteA','stdcall',6,'HINSTANCE','<=32')
    add('shell32.dll','ShellExecuteExA','stdcall',1,'WINBOOL','FALSE')
    add('shell32.dll','SHFileOperationW','stdcall',1,'int','nonzero','filesystem')
    add('gdi32.dll','GetFontLanguageInfo','stdcall',1,'DWORD','GDI_ERROR')
    add('gdi32.dll','GetOutlineTextMetricsA','stdcall',3,'UINT','zero')
    add('kernel32.dll','GetTempPathA','stdcall',2,'DWORD','zero or required length','filesystem')
    add('kernel32.dll','ExpandEnvironmentStringsA','stdcall',3,'DWORD','zero or required length')
    add('kernel32.dll','GetComputerNameA','stdcall',2,'BOOL','FALSE')
    add('kernel32.dll','GetVersion','stdcall',0,'DWORD','none')
    add('kernel32.dll','lstrcpyA','stdcall',2,'LPSTR','NULL')
    add('kernel32.dll','lstrcmpiA','stdcall',2,'int','none')

    for result,error,entries in [
        ('HDC','NULL',{'CreateCompatibleDC':1}),
        ('HBITMAP','NULL',{'CreateDIBSection':6}),
        ('HFONT','NULL',{'CreateFontIndirectA':1,'CreateFontIndirectW':1}),
        ('WINBOOL','FALSE',{'DeleteDC':1,'DeleteObject':1,'MoveToEx':4}),
        ('HGDIOBJ','NULL',{'SelectObject':2,'GetCurrentObject':2}),
        ('int','zero',{'GetObjectA':3,'GetObjectW':3,'SetBkMode':2,'SetMapMode':2}),
        ('LONG','zero',{'SetBitmapBits':3}),
        ('COLORREF','CLR_INVALID',{'SetBkColor':2,'SetTextColor':2}),
        ('UINT','GDI_ERROR',{'SetTextAlign':2}),
        ('WINBOOL','FALSE',{'GetTextMetricsA':2,'GetTextMetricsW':2,'ExtTextOutA':8,'ExtTextOutW':8}),
        ('DWORD','zero',{'GetCharacterPlacementA':6,'GetCharacterPlacementW':6}),
        ('DWORD','GDI_ERROR',{'GetGlyphOutlineA':7,'GetGlyphOutlineW':7}),
    ]:
        for api,words in entries.items():
            add('gdi32.dll',api,'stdcall',words,result,error)
    for dll in ('msvcr71.dll','msvcrt.dll'):
        for api in ('_CIacos','_CIasin','_CIsinh','_CIpow','_CIfmod'):
            error={'_CIsinh':'infinity on overflow','_CIpow':'NaN or infinity'}.get(api,'NaN on domain error')
            add(dll,api,'x87',0,'ST(0)',error)
        if dll=='msvcrt.dll':
            for api in ('_CIcosh','_CIexp','_CIsqrt','_CItanh'):
                add(dll,api,'x87',0,'ST(0)','none' if api=='_CItanh' else 'errno')
        add(dll,'qsort','cdecl',4,'void','none',blocking=None)
        add(dll,'??2@YAPAXI@Z','cdecl',1,'pointer','bad_alloc')
        for api in ('_fstat','_stat'):
            add(dll,api,'cdecl',2,'int','-1','filesystem',False)
        if dll=='msvcrt.dll':
            add(dll,'_setjmp3','cdecl',None,'int','none')
            add(dll,'longjmp','cdecl',2,'void','nonlocal return')
        else:
            add(dll,'_aligned_malloc','cdecl',2,'void *','NULL and errno')
            add(dll,'??_V@YAXPAX@Z','cdecl',1,'void','none')
        add(dll,'_snprintf','cdecl',None,'int','negative')
        add(dll,'sscanf','cdecl',None,'int','EOF or short count')
        add(dll,'__uncaught_exception','cdecl',0,'bool','none')
        add(dll,'___lc_codepage_func','cdecl',0,'unsigned','none')
        add(dll,'___lc_handle_func','cdecl',0,'pointer','none')
        if dll=='msvcr71.dll':
            add(dll,'___lc_collate_cp_func','cdecl',0,'unsigned','none')
            add(dll,'fscanf','cdecl',None,'int','EOF or short count')
            add(dll,'_setmode','cdecl',2,'int','-1 and errno')
            add(dll,'setvbuf','cdecl',4,'int','nonzero')
            add(dll,'___mb_cur_max_func','cdecl',0,'int','none')
            # Zero stack inputs in the locked DLL, checked by tests/locale_abi.py.
            add(dll,'___setlc_active_func','cdecl',0,'int','none')
            add(dll,'___unguarded_readlc_active_add_func','cdecl',0,'int *','none')
        else:
            for api in ('___setlc_active_func','___unguarded_readlc_active_add_func'):
                add(dll,api,'cdecl',None,'unknown')

    for api,n,result in [
        ('??0Vect3@NovintHFX@@QAE@ABN00@Z',3,'this'),
        ('??0mouse_settings@ApplicationData@NovintHFX@@QAE@XZ',0,'this'),
        ('?AttachApplication@HapticsSystem@NovintHFX@@QAE_NAAUApplicationData@2@@Z',1,'bool')]:
        error='FALSE offline' if result=='bool' else 'trap on invalid range'
        add('novinthfx.dll',api,'thiscall',n,result,error,browser='input')
    for api,n,result in [
        ('??0CBF2VoipServer@BF2VoipServer@@QAE@XZ',0,'this'),
        ('??1CBF2VoipServer@BF2VoipServer@@QAE@XZ',0,'void'),
        ('?Shutdown@CBF2VoipServer@BF2VoipServer@@QAE?AW4VRESULT@VOIP@@XZ',0,'VRESULT'),
        ('?Update@CBF2VoipServer@BF2VoipServer@@QAE?AW4VRESULT@VOIP@@XZ',0,'VRESULT'),
        ('?Initialize@CBF2VoipServer@BF2VoipServer@@QAE?AW4VRESULT@VOIP@@_N@Z',1,'VRESULT'),
        ('?CreateInstance@CBF2VoipServer@BF2VoipServer@@QAE?AW4VRESULT@VOIP@@IV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@AAH@Z',9,'VRESULT')]:
        error=('trap on invalid object' if result!='VRESULT' else
               'zero offline or trap on invalid object' if api.startswith('?Shutdown@') else
               '-1 offline or trap on invalid output' if api.startswith('?CreateInstance@') else '-1 offline')
        add('bf2voipserver.dll',api,'thiscall',n,result,error,browser='audio')
    return table


def _maple_isolated_contracts():
    table={}
    def group(lib,names,error,browser='none',wait=False):
        for name in names.split():
            key=lib+'.dll',name
            if key in table:
                raise ValueError('duplicate isolated contract '+name)
            table[key]=(error,browser,wait)
    group('wininet','InternetOpenA InternetOpenW InternetConnectA InternetConnectW InternetOpenUrlW '
          'HttpOpenRequestA HttpOpenRequestW FtpOpenFileA','NULL')
    group('wininet','FtpGetFileSize InternetSetFilePointer InternetSetStatusCallbackA','0xffffffff')
    group('wininet','InternetReadFile InternetWriteFile InternetQueryDataAvailable InternetCloseHandle '
          'InternetGetLastResponseInfoW InternetSetCookieW HttpAddRequestHeadersA HttpEndRequestW '
          'HttpSendRequestA HttpSendRequestW HttpSendRequestExW HttpQueryInfoW FtpGetFileA','FALSE')
    group('advapi32','RegCreateKeyExA RegSetValueExA RegCreateKeyExW RegSetValueExW RegOpenKeyExW RegQueryValueExW RegQueryValueA','nonzero LSTATUS')
    group('gdi32','CreateCompatibleDC SelectObject','NULL','graphics')
    group('gdi32','DeleteDC DeleteObject GetTextMetricsA TextOutA','FALSE','graphics')
    group('gdi32','GetObjectA SetBkMode','zero','graphics')
    group('gdi32','SetTextColor','CLR_INVALID','graphics')
    group('imm32','ImmGetContext','NULL','input')
    group('imm32','ImmReleaseContext','FALSE','input')
    group('kernel32','CreateEventW GetEnvironmentStringsW GlobalAlloc HeapCreate HeapReAlloc lstrcatA lstrcpyA','NULL')
    group('kernel32','CreateFileMappingA MapViewOfFile','NULL','filesystem')
    group('kernel32','CreateFileA FindFirstFileA','INVALID_HANDLE_VALUE','filesystem')
    group('kernel32','CreateProcessA','FALSE or unsupported arguments','filesystem')
    group('kernel32','GetFileAttributesA','INVALID_FILE_ATTRIBUTES','filesystem')
    group('kernel32','GetFileType','FILE_TYPE_UNKNOWN','filesystem')
    group('kernel32','GetTempPathA GetTempPathW GetSystemDirectoryW','zero or required length','filesystem')
    group('kernel32','DeleteFileA FindNextFileA UnmapViewOfFile','FALSE','filesystem')
    group('kernel32','GetVolumeInformationA GetCPInfo','none (always TRUE)')
    group('kernel32','FreeEnvironmentStringsW','FALSE')
    group('kernel32','GetModuleFileNameW','zero or truncated path')
    group('kernel32','CreateToolhelp32Snapshot GetStdHandle','INVALID_HANDLE_VALUE')
    group('kernel32','GetStringTypeW GetStringTypeA GetStringTypeExA GetVersionExW FileTimeToLocalFileTime','FALSE')
    group('kernel32','GetTimeZoneInformation','0xffffffff')
    group('kernel32','GetACP GetCommandLineA GetProcessHeap GetVersion SetHandleCount','none')
    group('kernel32','SetErrorMode SetUnhandledExceptionFilter','previous value')
    group('kernel32','ExitProcess ExitThread FatalAppExitA','nonlocal exit')
    group('kernel32','FindResourceA FindResourceW FindResourceExW LoadResource LockResource SizeofResource','zero')
    group('kernel32','OpenProcess CreateIoCompletionPort','NULL')
    group('kernel32','PostQueuedCompletionStatus','FALSE')
    group('kernel32','GetQueuedCompletionStatus','FALSE',wait=True)
    group('kernel32','GetExitCodeProcess SetConsoleCtrlHandler','FALSE')
    group('kernel32','TerminateProcess TerminateThread','FALSE or nonlocal exit')
    group('user32','MessageBoxA MessageBoxW','zero','window')
    group('kernel32','GlobalFree','original handle')
    group('kernel32','HeapSize ResumeThread','0xffffffff')
    group('kernel32','IsBadReadPtr IsValidCodePage','predicate')
    group('kernel32','LCMapStringW LCMapStringA GetLocaleInfoA GetLocaleInfoW CompareStringA CompareStringW','zero')
    group('kernel32','GetOEMCP GetThreadLocale GetUserDefaultLCID GetConsoleCP GetConsoleOutputCP GlobalMemoryStatus lstrlenW','none')
    group('kernel32','IsValidLocale','predicate')
    group('kernel32','RaiseException','SEH dispatch or unhandled exception','none',None)
    group('msvcr80','__CxxFrameHandler3','exception disposition or fatal unwind error','none',None)
    group('msvcrt','_ftol','integer indefinite and x87 invalid flag')
    group('msvcr71','_ftol','integer indefinite and x87 invalid flag')
    group('msvcr71','__CxxFrameHandler','exception disposition or fatal unwind error','none',None)
    group('msvcrt','__CxxFrameHandler','exception disposition or fatal unwind error','none',None)
    group('user32','CharPrevA CharNextA','invalid access stops guest')
    group('user32','UnhookWindowsHookEx','FALSE with error 1404','input')
    group('winmm','waveOutOpen waveOutClose waveOutReset waveOutWrite waveOutPrepareHeader '
          'waveOutUnprepareHeader','nonzero MMRESULT','audio')
    # The wide find APIs stat each returned item, even on a cached name list.
    group('kernel32','GetFileAttributesExA GetFileInformationByHandle CreateDirectoryA CreateDirectoryW '
          'RemoveDirectoryA RemoveDirectoryW SetFileAttributesA SetFileAttributesW','FALSE','filesystem',True)
    group('kernel32','CopyFileA DeleteFileW MoveFileW FindNextFileW','FALSE','filesystem',True)
    group('kernel32','CreateFileW FindFirstFileW','INVALID_HANDLE_VALUE','filesystem',True)
    group('kernel32','GetFileAttributesW','INVALID_FILE_ATTRIBUTES','filesystem',True)
    group('msvcrt','fclose','EOF','filesystem')
    group('netapi32','Netbios','NRC_BRIDGE')
    group('ole32','CoInitialize','FAILED(hr)')
    group('ole32','CoUninitialize','none')
    group('ole32','CoCreateInstance','FAILED(hr)')
    group('oleaut32','#8 VariantInit','none')
    group('oleaut32','#9 #10 #11 #12 VariantChangeType VariantClear VariantCopy VariantCopyInd','FAILED(hr)',wait=None)
    group('shell32','SHGetSpecialFolderPathA','FALSE','filesystem')
    group('user32','DestroyWindow','FALSE','window',None)
    group('user32','FindWindowA LoadIconA','NULL','window')
    group('user32','GetClientRect GetWindowRect ScreenToClient UnregisterClassA ValidateRect','FALSE','window')
    group('user32','GetDesktopWindow PostQuitMessage','none','window')
    group('user32','GetWindowLongA SetWindowLongA','zero or valid zero field','window')
    group('user32','MapVirtualKeyA','zero','input')
    group('user32','SetRect','none (always TRUE)')
    group('user32','GetCursorPos','none (always TRUE)','input')
    group('user32','SetWindowPos','none (always TRUE)','window',None)
    group('user32','ShowWindow','previous visibility','window')
    group('user32','wsprintfA','trap on unsupported format or invalid output')
    group('version','GetFileVersionInfoA VerQueryValueA','FALSE','filesystem')
    group('version','GetFileVersionInfoSizeA','zero','filesystem')
    group('winmm','mmioOpenA','NULL','filesystem',True)
    group('winmm','mmioRead mmioSeek','-1','filesystem',True)
    group('winmm','mmioAscend mmioDescend mmioClose','nonzero MMRESULT','filesystem',True)
    group('winmm','midiOutLongMsg','nonzero MMRESULT','audio',None)
    group('winmm','midiOutClose midiOutOpen midiOutPrepareHeader midiOutReset midiOutShortMsg '
          'midiOutUnprepareHeader','nonzero MMRESULT','audio')
    group('winmm','timeBeginPeriod timeEndPeriod','nonzero MMRESULT','clock')
    group('winmm','timeGetTime','none','clock')
    group('ws2_32','htons htonl WSASetLastError','none')
    group('ws2_32','inet_ntoa gethostbyname gethostbyaddr getservbyname getservbyport','NULL')
    group('ws2_32','WSARecv WSASend WSAConnect','SOCKET_ERROR','network',True)
    group('ws2_32','WSASocketW','INVALID_SOCKET','network')
    group('ws2_32','ioctlsocket','SOCKET_ERROR','network')
    group('ws2_32','WSAStartup #115','nonzero','network')
    group('ws2_32','WSACleanup getpeername','SOCKET_ERROR','network')
    group('icmp','IcmpCreateFile','INVALID_HANDLE_VALUE')
    group('icmp','IcmpCloseHandle','FALSE')
    group('icmp','IcmpSendEcho','zero')
    group('iphlpapi','GetBestInterface','nonzero DWORD')
    group('advapi32','OpenProcessToken AllocateAndInitializeSid InitializeSecurityDescriptor '
          'SetSecurityDescriptorDacl SetSecurityDescriptorSacl GetSecurityDescriptorSacl LookupPrivilegeValueA','FALSE')
    group('advapi32','FreeSid','input pointer')
    group('advapi32','SetEntriesInAclW','nonzero DWORD')
    group('kernel32','Process32First Process32Next Thread32First Thread32Next CreateProcessW','FALSE')
    group('kernel32','WinExec','<=31')
    group('kernel32','EnumSystemLocalesA','FALSE',wait=None)
    group('kernel32','FormatMessageA FormatMessageW','zero')
    group('advapi32','RegDeleteValueA RegEnumValueA','nonzero LSTATUS')
    group('gdi32','CreateDIBSection CreateFontIndirectA CreateFontIndirectW','NULL','graphics')
    group('gdi32','ExtTextOutW GetTextExtentPoint32A GetTextExtentPoint32W GetTextMetricsW','FALSE','graphics')
    group('gdi32','SetTextAlign','GDI_ERROR','graphics')
    group('imm32','ImmAssociateContext','NULL or no previous context','input')
    group('imm32','ImmCreateContext','NULL','input')
    group('imm32','ImmDestroyContext ImmNotifyIME','FALSE','input')
    group('imm32','ImmGetProperty','zero or unsupported property','input')
    group('iphlpapi','GetAdaptersInfo','87 invalid length or 232 no data')
    group('kernel32','DecodePointer EncodePointer lstrcmpA lstrcmpiA','none')
    group('kernel32','InitializeCriticalSectionAndSpinCount IsWow64Process','FALSE')
    group('kernel32','GetProfileStringA','zero or empty default','filesystem')
    # These ACM calls decode locally. Driver registration and enumeration
    # have callbacks and are intentionally outside this list.
    group('msacm32','acmDriverClose acmDriverID acmDriverOpen acmStreamClose acmStreamConvert '
          'acmStreamOpen acmStreamPrepareHeader acmStreamSize acmStreamUnprepareHeader','nonzero MMRESULT')
    group('msvcrt','abs towlower wcsncpy','none')
    group('msvcrt','cos fmod sin','NaN on domain error')
    group('msvcrt','_beginthreadex','zero and errno','none',None)
    group('ole32','CoCreateGuid','FAILED(hr)','random')
    group('shlwapi','PathAppendW PathRemoveFileSpecW PathCanonicalizeW StrToIntExW','FALSE')
    group('shlwapi','PathGetDriveNumberW','-1')
    group('shlwapi','PathRemoveBackslashW','NULL')
    group('shlwapi','PathRemoveBlanksW PathStripPathW','none')
    group('user32','CallNextHookEx','hook result','input',None)
    group('user32','DialogBoxParamA','-1','window',True)
    group('user32','EndDialog KillTimer','FALSE','window')
    group('user32','SetTimer GetWindowThreadProcessId','zero','window')
    group('user32','GetTopWindow GetWindow','NULL or no window','window')
    group('user32','IsWindow InSendMessage','predicate','window')
    group('user32','EqualRect IsRectEmpty PtInRect','predicate')
    group('user32','IntersectRect UnionRect','FALSE on empty or invalid rectangle')
    group('user32','OffsetRect SetRectEmpty CopyRect InflateRect','FALSE')
    group('user32','DrawTextA','zero','graphics')
    group('gdi32','CreateFontA','NULL','graphics')
    group('dsound','DirectSoundEnumerateA','failed HRESULT','audio',None)
    group('msacm32','acmDriverDetailsA','nonzero MMRESULT','audio')
    group('msacm32','acmDriverAddA acmDriverEnum acmFormatEnumA','nonzero MMRESULT','audio',None)
    group('user32','MsgWaitForMultipleObjects','WAIT_FAILED','window',True)
    group('user32','SetWindowsHookExA','NULL','input')
    return table


_MAPLE_ISOLATED=_maple_isolated_contracts()


def annotate_maple_isolated(row,*,partial=False):
    """Describe reviewed guest entry points only after their suite has matched."""
    contract=_MAPLE_ISOLATED.get((row['dll'],row['api']))
    if not contract or row['project']!='ReMaple':
        return
    if not row.get('calls') and not partial:
        return
    if not row.get('isolated') or row.get('status')=='conflict':
        raise ValueError('missing isolated handler '+row['api'])
    if row.get('status')=='stub':
        # The kit null entry remains in the ledger alongside the active project override.
        bindings=row.get('project_bindings',[])
        handler=row['isolated'].partition('::')[2]
        source='runtime/startup.cpp'
        if (row['dll'],row['api'])==('gdi32.dll','CreateFontA'):
            source='backends/graphics/gdi-text.cpp'
            if row['isolated']!='registration::create_ansi' or row.get('words')!=14:
                raise ValueError('unexpected ANSI font registration')
        if (row.get('opt_in') or len(bindings)!=1 or not handler or handler=='nullptr'
                or bindings[0].get('handler')!=handler or bindings[0].get('source')!=source):
            raise ValueError('unverified null shim override '+row['api'])
    error,browser,wait=contract
    row.update(error=error,browser=browser,blocking=wait,thread='guest')


def check_shared_abi(rows):
    """Compare effective declarations across consumers, including vararg prefixes."""
    signatures={}
    shared=set()
    for row in rows:
        dll,api=row['dll'].lower(),row['api']
        key=dll,api
        result=row.get('returns')
        if result=='WINBOOL':
            result='BOOL'
        # These two i386 handlers return the disposition enum in EAX.
        if (dll in ('msvcr71.dll','msvcrt.dll') and api in ('__CxxFrameHandler','_except_handler3')
                and result=='EXCEPTION_DISPOSITION'):
            result='int'
        signature=(row.get('convention'),row.get('words'),tuple(row.get('argument_bits',[])),result)
        if key in signatures:
            project,prior=signatures[key]
            if project==row['project'] or key in shared:
                raise ValueError(('duplicate API',row['project'],key))
            if prior!=signature:
                raise ValueError(('cross-project ABI conflict',key,prior,signature))
            shared.add(key)
        else:
            signatures[key]=row['project'],signature
    return shared


def check_kit_duplicates(table):
    """Audit the pinned kit's duplicate chains, including unused literal exports."""
    folder=('shfolder.dll','SHGetFolderPathA')
    same=Contract('stdcall',5,'misc.cpp::s_SHGetFolderPathA')
    expected={folder:[same,same]}
    for dll,api,n,handler in [
        ('dinput.dll','DirectInputCreateA',4,'DirectInputCreateA'),
        ('dinput8.dll','DirectInput8Create',5,'DirectInput8Create'),
        *(('winmm.dll','waveOut'+name,n,fn) for name,n,fn in [
            ('Open',6,'open_wave'),('Close',1,'close_wave'),('GetNumDevs',0,'num_devices'),
            ('GetPosition',3,'position'),('PrepareHeader',3,'prepare'),('UnprepareHeader',3,'unprepare'),
            ('Reset',1,'reset_wave'),('SetVolume',2,'set_volume'),('Write',3,'write_wave')])]:
        unit='waveout' if dll=='winmm.dll' else 'dinput'
        expected[dll,api]=[Contract('stdcall',n,'misc.cpp::nullptr',status='stub'),
                           Contract('stdcall',n,'../dx/'+unit+'.cpp::'+handler)]
    if table.duplicates!=expected.keys():
        raise ValueError(('unexpected kit duplicates',table.duplicates^expected.keys()))
    for key,chain in expected.items():
        if table.chains.get(key)!=chain or table.get(key)!=chain[-1]:
            raise ValueError(('changed shim precedence',key))
