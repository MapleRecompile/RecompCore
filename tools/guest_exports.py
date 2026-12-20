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
    images=json.loads((base/'dll-inputs-media.json').read_text())
    images['MapleStory.exe']={'sha256':json.loads((project/'runtime/v083/boot-seeds.json').read_text())['image_sha256']}
    for dll,meta in images.items():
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


def import_kinds(project,locks):
    import subprocess
    import sys
    from tools.api_matrix import bf_imports
    locked={name.lower():sha for name,sha in locks.items()}
    tables=bf_exports((project/'generated/client/src/initializers/modules.inc').read_text())
    requests={}
    for _,dll,api in bf_imports(project):
        if dll.lower() in locked:
            requests.setdefault(dll.lower(),set()).add(api)
    report=json.loads(subprocess.check_output([sys.executable,'-B','tests/import_kinds.py'],
        input=json.dumps({dll:sorted(names) for dll,names in requests.items()}),text=True,cwd=project))
    if report.keys()!=requests.keys():
        raise ValueError('incomplete module evidence')
    data={}
    for dll,group in sorted(report.items()):
        exports=group['exports']
        if group['sha256']!=locked[dll] or exports.keys()!=requests[dll]:
            raise ValueError('wrong PE evidence '+dll)
        for name,(kind,rva) in exports.items():
            if (kind not in ('data','executable','forwarded') or type(rva) is not int or rva<=0
                    or dll in tables and tables[dll].get(name)!=rva):
                raise ValueError(('unexpected guest export',dll,name,kind,rva))
        data[dll]=dict(sha256=locked[dll],total=len(exports),
                       data=sorted(k for k,v in exports.items() if v[0]=='data'),
                       forwarded=sorted(k for k,v in exports.items() if v[0]=='forwarded'))
        if dll=='dice_py.dll':
            data[dll]['python']=group['python']
    return data


def annotate_data(rows,report):
    pending={(dll,name) for dll,group in report.items() for name in group['data']}
    for row in rows:
        key=row['dll'],row['api']
        if row['project']!='ReBF2' or key not in pending:
            continue
        if (not row['owners'] or row['calls'] or row.get('convention')
                or row.get('words') is not None or row.get('declaration')):
            raise ValueError(('function evidence for data import',key))
        row['declaration']='i386 PE data export (non-executable section)'
        pending.remove(key)
    if pending:
        raise ValueError(('unknown data exports',pending))
