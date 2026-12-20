"""x86 import contracts. A registered shim does not prove API semantics."""
from dataclasses import dataclass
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
        if self.convention == 'cdecl':
            pop = 0
        elif self.convention == 'stdcall' and self.words is not None:
            pop = self.words
        else:
            raise ValueError('unknown signature')
        if after != (before + 4 + 4*pop) & 0xffffffff:
            raise ValueError('unbalanced x86 stack')


class Registry(dict):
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


def shim_registry(sources):
    table = Registry()
    table.duplicates = set()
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
        ('ReadFile',5,'BOOL','FALSE'), ('WriteFile',5,'BOOL','FALSE'),
        ('GetProcAddress',2,'pointer','NULL'), ('GetSystemTimeAsFileTime',1,'void','none'),
        ('HeapAlloc',3,'pointer','NULL'), ('HeapFree',3,'BOOL','FALSE'),
        ('VirtualAlloc',4,'pointer','NULL'), ('VirtualFree',3,'BOOL','FALSE')]:
        io = name in ('ReadFile','WriteFile','GetFileSize','GetFileSizeEx','SetFilePointer')
        result.register('kernel32.dll',name,Contract('stdcall',words,'',returns,error,
                        name.startswith('WaitFor') or name in ('ReadFile','WriteFile'),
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
    if 'convention' in row and (row['convention'],row['words'])!=(contract.convention,contract.words):
        row['status']='conflict'
        return
    row.update(convention=contract.convention,words=contract.words,argument_bits=[32]*contract.words,
               returns=contract.returns,error=contract.error,blocking=contract.blocking,
               thread=contract.thread,browser=contract.browser)
