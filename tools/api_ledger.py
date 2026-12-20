"""Rebuild per-interface evidence from two compact startup reports and local imports."""
import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0,str(ROOT))
from tools.api_matrix import bf_imports, maple_imports, inventory, enrich
from tools.api_summary import report
from tools.scene_calls import events


def classify(row, audited):
    """Partial requires scoped evidence. Lookup success or a switch label is insufficient."""
    key = row['project'],row['dll'],row['api']
    checks = audited.get(key,0)
    bindings = row.get('project_bindings',[])
    if checks and (not 0 < checks <= row['calls'].get('node-startup',0) or not row.get('candidate')):
        raise ValueError(('unmatched audit',key))
    if row['status']=='conflict':
        return 'unverified','signature-conflict'
    if checks:
        return 'partial',f'compare_boot.py@bf65766 ({checks})'
    if row['absent'] and not row['resolved'] and not row['calls']:
        return 'missing','lookup-only'
    if row['status']=='stub' and not bindings:
        return 'missing','null-shim'
    suites = sorted({b['isolated']['test'] for b in bindings if b.get('isolated')})
    if suites:
        return 'unverified','listed: '+'|'.join(suites)
    return 'unverified',''


def generate(rows, audited, out):
    writer=csv.writer(out,lineterminator='\n')
    writer.writerow(['project','dll','api','owners','calls','resolved','absent','coverage','evidence',
                     'location_or_candidate','convention','stack_words','argument_bits','returns',
                     'failure','blocking','thread','browser','duplicate'])
    seen=set()
    counts=Counter()
    for row in rows:
        key=row['project'],row['dll'],row['api']
        if key in seen:
            raise ValueError(('duplicate inventory row',key))
        seen.add(key)
        status,evidence=classify(row,audited)
        counts[key[0],status]+=1
        locations=[]
        for entry in row.get('project_bindings',[]):
            if 'alias_of' in entry:
                locations.append('alias '+entry['alias_of'])
            else:
                locations.append(entry['source']+'::'+entry['handler'])
        if row.get('implementation') or row.get('candidate'):
            locations.append(row.get('implementation') or row['candidate'])
        activity=['|'.join(f'{scene}={n}' for scene,n in sorted(row[field].items()))
                  for field in ('calls','resolved','absent')]
        writer.writerow([*key,'|'.join(row['owners']),*activity,status,evidence,'|'.join(locations),
                         row.get('convention'),row.get('words'),'|'.join(map(str,row.get('argument_bits',[]))),
                         *(row.get(k) for k in ('returns','error','blocking','thread','browser','duplicate'))])
    if audited.keys()-seen:
        raise ValueError('audit outside inventory')
    return counts


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bf',type=Path)
    parser.add_argument('maple',type=Path)
    args=parser.parse_args()
    baseline=ROOT/'docs/baselines'
    bf=baseline/'bf-startup-api.json'
    audits={}
    for name,count in json.loads(bf.read_text())['audited'].items():
        dll,api=name.split('!',1)
        key='ReBF2',dll.lower(),api
        if key in audits or type(count) is not int or count<=0:
            raise ValueError(name)
        audits[key]=count
    rows=inventory({'ReBF2':bf_imports(args.bf),'ReMaple':maple_imports(args.maple)},
                   events(bf,baseline/'maple-offline-api.json'))
    rows=list(enrich(rows,args.bf,args.maple))
    from io import StringIO
    ledger,summary=StringIO(),StringIO()
    print(generate(rows,audits,ledger))
    report(rows,summary)
    for name,data in [('api-ledger',ledger),('api-coverage',summary)]:
        (ROOT/'docs/plan'/f'{name}.csv').write_text(data.getvalue())
