"""Compare ReMaple's kit COM registrations with i686 vtable declarations."""
import re


def check(kit,declarations):
    verified={}
    expected={key for key in declarations if '::' in key}
    for filename in ('d3d8.cpp','dsound.cpp','dinput.cpp'):
        source=(kit/'dx'/filename).read_text()
        source=re.sub(r'//[^\n]*|/\*.*?\*/','',source,flags=re.S)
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
                verified[key]=f'dx/{filename}::{table}[{slot}]={handler}'
    if expected-verified.keys():
        raise ValueError(('missing COM registration',sorted(expected-verified.keys())))
    return verified
