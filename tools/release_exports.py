"""Replay linked library edge cases at both guest dispatch widths."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
TEST=ROOT/'tests/release_exports.mjs'
BASE=ROOT/'docs/baselines/bf-release-exports.json'


def collect(project):
    wasm=json.loads((BASE.parent/'bf-import-parity.json').read_text())['wasm']
    data={'fixture':hashlib.sha256(TEST.read_bytes()).hexdigest(),'wasm':wasm}
    for name in ('sound','math','numeric','pattern','memory'):
        left,right=[json.loads(subprocess.check_output(['node',TEST,project,name,str(step)],timeout=120))
                    for step in (1,4096)]
        if left!=right or left['wasm']!=wasm:
            raise ValueError('different linked edge cases '+name)
        data[name]=left
    for name in ('string_errors','string_edges','stream_errors','vc7_contention'):
        script=TEST.with_name(name+'.mjs')
        left,right=[json.loads(subprocess.check_output(['node',script,project,str(step)],timeout=180))
                    for step in (1,4096)]
        if left!=right or left['wasm']!=wasm:
            raise ValueError('different linked cases '+name)
        data[name]=dict(left,fixture=hashlib.sha256(script.read_bytes()).hexdigest())
    return data


def attach(rows,data):
    if data!=json.loads(BASE.read_text()):
        raise ValueError('stale linked release cases')
    index={(r['dll'],r['api']):r for r in rows if r['project']=='ReBF2'}
    for suite,dll,count in [('numeric','d3dx9_25.dll',18),('pattern','pcregexp.dll',7),('memory','memory.dll',2)]:
        report=data[suite]
        if report['dll']!=dll or len(report['entries'])!=count:
            raise ValueError('incomplete edge cases '+suite)
        for api,entry in report['entries'].items():
            row=index[dll,api]
            if (entry['cc']!=row['convention'] or entry['words']!=row['words']
                    or not row.get('isolated') or not entry['calls']):
                raise ValueError('changed linked signature '+api)
            if suite=='numeric':
                if api in ('D3DXFloat32To16Array','D3DXVec3TransformCoordArray'):
                    detail,error='Empty array leaves output untouched.','zero count returns destination'
                elif api=='D3DXGetShaderVersion':
                    detail,error='End token without a version header.','reads first token'
                elif api in ('D3DXMatrixRotationYawPitchRoll','D3DXMatrixRotationZ','D3DXMatrixScaling','D3DXMatrixTranslation'):
                    detail,error='NaN operand, guard words intact.','NaN in output'
                elif api.startswith(('D3DXMatrixOrtho','D3DXMatrixPerspective','D3DXVec3TransformCoord')):
                    detail,error='Degenerate projection, guard words intact.','nonfinite output'
                else:
                    detail,error='Zero operands, guard words and output checked.','returns destination'
            elif suite=='pattern':
                detail='Unclosed group with both constructors. No match, null marker, empty capture, reset and destruction.'
                error='invalid pattern yields no match'
            elif api.startswith('?bf_free@'):
                detail,error='Null free followed by status query.','null accepted'
            else:
                detail,error='Empty and null query return identical Final status.','static status'
            row.update(error=error,scope=row['scope']+' release_exports.mjs: '+detail)
    errors=data['string_errors']['entries']
    edges=data['string_edges']
    if len(errors)!=23 or len(edges['checks'])!=96 or errors.keys()&edges['checks'].keys():
        raise ValueError('incomplete VC7 edge cases')
    for api,entry in errors.items():
        row=index['msvcp71.dll',api]
        if (row['convention']!='thiscall' or row['words']!=entry['words'] or
                entry['expected'] not in ('out_of_range','length_error')):
            raise ValueError('unexpected VC7 exception '+api)
        row.update(error=entry['expected'],scope=row['scope']+' string_errors.mjs checks exception record, type, unchanged source and process exit.')
    streams=data['stream_errors']
    if len(streams['checks'])!=31 or streams['checks'].keys()&(errors.keys()|edges['checks'].keys()):
        raise ValueError('incomplete stream failure checks')
    for name in ('string_edges','stream_errors'):
        cases=data[name]
        for api,detail in cases['checks'].items():
            row=index['msvcp71.dll',api]
            entry=cases['entries'][api]
            if (entry['cc']!=row['convention'] or entry['words']!=row['words'] or
                    not entry['calls'] or sorted(row['owners'])!=entry['owners']):
                raise ValueError('changed VC7 ABI '+api)
            row['scope']+=f' {name}.mjs checks {detail}.'
            if detail in ('heap storage','self alias') or api.startswith('??0?$basic_') and 'stream' in api:
                row['error']='allocation failure untested'
            else:
                row['error']=detail
    locks=data['vc7_contention']['entries']
    if len(locks)!=4:
        raise ValueError('missing VC7 lock tests')
    for api,entry in locks.items():
        row=index['msvcp71.dll',api]
        if (row['error']!='contention untested' or row['convention']!='thiscall'
                or row['words']!=entry['words'] or entry['calls']!=(4 if '_Lockit' in api else 2)):
            raise ValueError('unexpected VC7 lock '+api)
        row.update(error='wait until owner releases',
                   scope='vc7_contention.mjs checks blocked peer, scheduling, ownership transfer, resumed stack and final unlock. '+row['scope'].replace(' only.', '.'))
    engine=index['bf2audio.dll','getSoundEngine']
    if data['sound']!=dict(wasm=data['wasm'],before=True,stable=True,calls=3):
        raise ValueError('engine lifecycle mismatch')
    engine.update(error='cached getter, no host allocation on access',
                  scope=engine['scope']+' release_exports.mjs: same non-null pointer before and after explicit module startup, two-instruction cached reads. Engine creation outside getter not tested.')
    atan=index['msvcr71.dll','atan2']
    if data['math']!=dict(wasm=data['wasm'],calls=7):
        raise ValueError('atan2 fixture mismatch')
    atan.update(error='IEEE result, errno preserved on tested operands',
                scope=atan['scope']+' release_exports.mjs: four signed-zero pairs, infinities, either NaN input and errno sentinel.')


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    data=collect(args.project.resolve())
    if args.write:BASE.write_text(json.dumps(data,sort_keys=True,indent=2)+'\n')
    elif data!=json.loads(BASE.read_text()):raise ValueError('stale release cases')
