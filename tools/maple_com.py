"""Compare ReMaple's kit COM registrations with i686 vtable declarations."""
import re


def check(kit,declarations,generated=None):
    verified={}
    expected={key for key in declarations if '::' in key}
    for filename in ('d3d8.cpp','dsound.cpp','dinput.cpp'):
        location='dx/'+filename
        if generated and filename in ('d3d8.cpp','dsound.cpp'):
            location='build/wasm/generated/s4_'+filename
            source=(generated/('s4_'+filename)).read_text()
        else:
            source=(kit/location).read_text()
        source=re.sub(r'//[^\n]*|/\*.*?\*/','',source,flags=re.S)
        if generated and filename=='d3d8.cpp' and 'd3d8.dll!IDirect3DTexture8::AddDirtyRect' in expected:
            wrapper='void IF_D3DTEXTURE8_AddDirtyRect(X86 *c) { shared(c, IF_D3DTEXTURE9, "AddDirtyRect"); }'
            if wrapper not in ' '.join(source.split()):
                raise ValueError('missing generated dirty rectangle forwarding')
        if generated and filename in ('d3d8.cpp','dsound.cpp'):
            dll,api,words,fn,export=(
                ('d3d8.dll','Direct3DCreate8',1,'D8_Create','exports') if filename=='d3d8.cpp'
                else ('dsound.dll','DirectSoundCreate',3,'DirectSoundCreate','g_dsound_exports'))
            key=dll+'!'+api
            if key in declarations:
                compact=''.join(source.split())
                table=compact.partition('constImportShim'+export+'[]={')[2].partition('};')[0]
                entries=re.findall(r'\{"([^"]+)","([^"]+)",(\d+),(\w+)\}',table)
                targets=[(n,f) for lib,name,n,f in entries if lib.lower()==dll and name==api]
                if (targets!=[(str(words),fn)] or table.count('"'+api+'"')!=1
                        or f'imports_register({export},std::size({export}));' not in compact
                        or declarations[key][2]!=[32]*words):
                    raise ValueError('unexpected generated factory '+key)
                verified[key]=location+'::'+fn
        tables=dict(re.findall(r'ComMethod\s+(\w+)\[\]\s*=\s*\{(.*?)\};',source,re.S))
        define=r'com_define\(\w+,\s*"([^"]+)",\s*"(\w+)",\s*(\w+),\s*std::size\(\3\)\)'
        for dll,owner,table in re.findall(define,source):
            prefix=dll.lower()+'!'+owner+'::'
            if not any(key.startswith(prefix) for key in expected):
                continue
            body=tables[table]
            entry=r'\{\s*"(\w+)",\s*(\d+),\s*(\w+)\s*\}\s*,?'
            if re.sub(entry,'',body).strip():
                raise ValueError('unparsed COM table '+table)
            for slot,(method,words,handler) in enumerate(re.findall(entry,body)):
                key=prefix+method
                if key not in expected:
                    continue
                _,params,widths,index=declarations[key]
                if (key in verified or params[0]!=owner+' *' or
                        (index,sum(widths))!=(slot,32*int(words))):
                    raise ValueError(('COM registration mismatch',key,slot,words,index,widths))
                verified[key]=f'{location}::{table}[{slot}]={handler}'
    if expected-verified.keys():
        raise ValueError(('missing COM registration',sorted(expected-verified.keys())))
    if generated:
        pinned=check(kit,declarations)
        for key,entry in verified.items():
            if '::' not in key:
                continue
            handler=pinned[key].split('::',1)[1]
            if re.fullmatch(r'dsound.dll!IDirectSound(?:3DBuffer|Buffer|Notify)::QueryInterface',key):
                handler=handler.replace('=com_QueryInterface','=buffer_query_interface')
            if entry.split('::',1)[1]!=handler:
                raise ValueError(('unexpected generated vtable',key,entry,handler))
    return verified
