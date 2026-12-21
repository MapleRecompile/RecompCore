"""Replay the linked BF2 HKCU cases against Maple's real registration table."""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def registry_cases(project):
    header=(ROOT/'runtime/registry-enumeration.hpp').read_bytes()
    if header!=(project/'runtime/registry-enumeration.hpp').read_bytes():
        raise ValueError('different Core registry adapter')
    cases=json.loads((ROOT/'tests/registry_cases.json').read_text())
    address={'root':0x80000001}
    lines=[]
    pos=0x30000
    for key,value in cases['values'].items():
        address[key]=pos
        if isinstance(value,str):
            if len(value.encode('ascii'))>=32:
                raise ValueError('registry fixture string too long')
            lines.append(f'gm_put_str({pos},{json.dumps(value)},32);')
            pos+=32
        else:
            lines.append(f'wr32({pos},{value}u);')
            pos+=4
    def resolve(value):
        if isinstance(value,int):
            return str(value)+'u'
        if value.startswith('*'):
            return 'rd32('+resolve(value[1:])+')'
        return str(address[value])+'u'
    widths=dict(RegOpenKeyExA=5,RegOpenKeyA=3,RegCreateKeyExA=9,RegSetValueExA=6,RegQueryValueExA=6,RegCloseKey=1)
    if set(r[0] for r in cases['rows'])!=set(widths):
        raise ValueError('missing shared registry case')
    for api,args,status,outputs in cases['rows']:
        if len(args)!=widths[api]:
            raise ValueError('wrong registry call width '+api)
        entry=f'registry_entries.at("{api}")'
        lines.append(f'assert({entry}.argc_stdcall=={len(args)});')
        lines.append('assert(call('+entry+'.fn,{'+','.join(map(resolve,args))+'})=='+resolve(status)+');')
        for key,value in outputs.items():
            lines.append(f'assert(rd32({resolve(key)})=={resolve(value)});')
    lines.append('assert(regkeys().empty());')
    return ('\n'.join(lines)+'\n').encode()
