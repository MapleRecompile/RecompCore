"""Identify imports backed by guest export tables, separate from host shims."""
import hashlib
import json
import re


def bf_exports(text):
    modules={}
    for dll,size,index,count in re.findall(
            r'\{"([^"]+)", \d+, (\d+), \d+, imports_\d+, \d+, exports_(\d+), (\d+)\}',text):
        body,=re.findall(r'Export exports_'+index+r'\[\] = \{(.*?)\};',text,re.S)
        exports=re.findall(r'\{(\d+), (?:"([^"]*)"|nullptr), (\d+)\}',body)
        if len(exports)!=int(count) or dll.lower() in modules:
            raise ValueError('changed export table '+dll)
        table=modules[dll.lower()]={}
        for address,name,ordinal in exports:
            if not 0<int(address)<int(size):
                continue
            for key in (name,'#'+ordinal):
                if key and table.setdefault(key,int(address))!=int(address):
                    raise ValueError('conflicting export '+key)
    if not modules:
        raise ValueError('no guest export tables')
    return modules


def maple_exports(project):
    import pefile
    base=project/'tools/bin/s3'
    modules={}
    for dll,meta in json.loads((base/'dll-inputs-media.json').read_text()).items():
        data=(base/'client'/dll).read_bytes()
        if hashlib.sha256(data).hexdigest()!=meta['sha256']:
            raise ValueError(dll)
        with pefile.PE(data=data,fast_load=True) as image:
            if image.FILE_HEADER.Machine!=0x14c:
                raise ValueError('expected i386 '+dll)
            image.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_EXPORT']])
            table=modules[dll.lower()]={}
            for e in image.DIRECTORY_ENTRY_EXPORT.symbols:
                if e.forwarder or not 0<e.address<image.OPTIONAL_HEADER.SizeOfImage:
                    continue
                for key in ('#'+str(e.ordinal),e.name and e.name.decode()):
                    if key and table.setdefault(key,e.address)!=e.address:
                        raise ValueError('conflicting export '+key)
    return modules


def annotate(rows,modules):
    for row in rows:
        dll,name=row['dll'],row['api']
        if (row.get('candidate') or row.get('implementation') or row.get('project_bindings')
                or not (row['owners'] or row['resolved']) or row['calls']):
            continue
        if name not in modules[row['project']].get(dll,{}):
            continue
        row['guest_export']='guest export '+dll+'!'+name
        if row.get('convention') or row.get('declaration'):
            continue
        if dll=='mss32.dll' and (match:=re.fullmatch(r'_AIL_\w+@(\d+)',name)):
            size=int(match[1])
            if size%4:
                raise ValueError('unaligned stdcall '+name)
            row.update(convention='stdcall',words=size//4,
                       declaration='i386 export suffix, stack bytes only')
        if name in ('DllGetClassObject','DllCanUnloadNow'):
            n=3 if name=='DllGetClassObject' else 0
            row.update(convention='stdcall',words=n,argument_bits=[32]*n,returns='HRESULT',
                       error='failed HRESULT' if n else 'S_FALSE if still in use',
                       declaration='MinGW combaseapi.h STDAPI')
