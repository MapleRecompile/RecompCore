"""Cross-check observed macro and vtable bindings against the pinned consumer."""
import json
import subprocess
import sys


def isolated_handlers(rows,project,kit):
    requested={row['dll']+'!'+row['api']:row for row in rows
               if row['project']=='ReMaple' and row['calls'] and not row.get('implementation')
               and row['status']!='conflict'}
    script="""
import boundaries, json, sys
hits=dict.fromkeys(json.load(sys.stdin),1)
report=boundaries.observed_interfaces({'inventory':dict(launches=[dict(api_hits=hits)])})
print(json.dumps({k:v['candidates'] for k,v in report['interfaces'].items()}))
"""
    sources=json.loads(subprocess.check_output([sys.executable,'-B','-c',script],
        input=json.dumps(list(requested)),text=True,cwd=project/'tools/s8'))
    for key,row in requested.items():
        if '::' in row['api']:
            # check_maple already checked the generated table, including
            # project-specific replacements of DirectSound QueryInterface.
            if row.get('candidate'):
                row['checked_handler']=row['candidate'].rsplit('=',1)[1]
            continue
        candidates=sources[key]
        if len(candidates)!=1:
            continue
        match=candidates[0]
        path=match['source']
        prefix='tools/vendor/recomp-kit/'
        if not path.startswith(prefix):
            continue
        relative=path.removeprefix(prefix)
        if (project/path).read_bytes()!=(kit/relative).read_bytes():
            raise ValueError('changed shim table '+path)
        aliases=[b.get('alias_of') for b in row.get('project_bindings',[])]
        if aliases!=([match['alias_of']] if 'alias_of' in match else []):
            continue
        argc=match['arguments']
        if argc=='ARGC_CDECL':
            if row.get('convention') not in ('cdecl','x87'):
                continue
        elif not argc.isdecimal() or row.get('convention')!='stdcall' or int(argc)!=row.get('words'):
            raise ValueError('unexpected macro signature '+key)
        handler=match['handler']
        row['candidate']=relative+'::'+handler
        row['checked_handler']=handler
