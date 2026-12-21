"""Index exact old/new traces by observed interface. Stack-only samples do not count."""
from collections import defaultdict
import csv
import hashlib
from io import StringIO
import json
from tools.maple_stacks import key as normalize


def paired(ledger,base,out):
    def read(name):
        return json.loads((base/(name+'.json')).read_text())
    evidence=defaultdict(list)
    def attach(project,suite,counts):
        for name,n in counts.items():
            dll,api=normalize(name)
            if type(n) is not int or n<0:
                raise ValueError(('invalid paired count',name,n))
            if not n:continue
            evidence[project,dll,api].append(f'{suite}={n}')

    boot=read('bf-stack')
    imports=read('bf-import-parity')
    pair=read('bf-dispatch-mixer')
    if boot['wasm']!=imports['wasm'] or pair['wasm']!=imports['wasm'] or boot['deferred']!=boot['resumed']:
        raise ValueError('inconsistent linked traces')
    for field in ('checked','resumed'):
        attach('ReBF2','boot-'+field,boot[field])
    from tools.compare_dispatch import SUITES
    if set(pair['suites'])!=set(SUITES):
        raise ValueError('incomplete paired suites')
    for suite,summary in pair['suites'].items():
        data=imports[suite]
        signature=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()
        if (summary['interfaces']!=len(data['counts']) or summary['signature']!=signature or summary['calls']!=sum(data['counts'].values())
                or data['wasm']!=imports['wasm'] or summary['trace']!=data['trace']):
            raise ValueError('stale dispatch pair '+suite)
        attach('ReBF2',suite,data['counts'])
    files=read('maple-files-pair')
    if files['reference']==files['wasm'] or not files['calls']:
        raise ValueError('missing file route control')
    attach('ReMaple','files',files['calls'])
    writer=csv.writer(out,lineterminator='\n')
    writer.writerow(['project','dll','observed','paired','other_evidence_only','paired_samples','other_apis'])
    groups=defaultdict(dict)
    for row in csv.DictReader(StringIO(ledger)):
        if not row['calls']:continue
        key=row['project'],row['dll']
        api=row['api']
        if api in groups[key]:raise ValueError(('duplicate observed key',key,api))
        groups[key][api]=evidence.get((*key,api),[])
    for key,entries in sorted(groups.items()):
        other=sorted(api for api,v in entries.items() if not v)
        details=['{}[{}]'.format(api,','.join(v)) for api,v in sorted(entries.items()) if v]
        writer.writerow([*key,len(entries),len(details),len(other),'|'.join(details),'|'.join(other)])
