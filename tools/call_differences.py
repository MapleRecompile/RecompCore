"""Compare uninstrumented and traced imports without assuming equal polling frequency."""
from collections import Counter
import csv
from io import StringIO


def differences(rows,bf,maple,out):
    expected={}
    for r in rows:
        for scene,n in r['calls'].items():
            if not scene.startswith(('audio-','fourth-job-','oman-','chrome-offline')):
                continue
            key=r['project'],r['dll'],r['api'],scene
            if key in expected or type(n) is not int or n<=0:
                raise ValueError(('invalid reference count',key,n))
            expected[key]=n
    writer=csv.writer(out,lineterminator='\n')
    writer.writerow(['project','dll','api','scene','reference','traced','delta','bf_js','bf_wasm','maple_wasm'])
    totals=Counter()
    for project,source,modes in [('ReBF2',bf,('cold','warm')),
                                 ('ReMaple',maple,('chrome-offline','audio-cold','audio-warm',
                                                   'fourth-job-cold','fourth-job-warm'))]:
        for r in csv.DictReader(StringIO(source.getvalue())):
            for mode in modes:
                if project=='ReBF2':
                    js=int(r[mode+'_direct'])+int(r[mode+'_resumed'])
                    wasm=int(r[mode+'_wasm'])
                    scene='oman-'+mode
                    count=js+wasm
                    detail=[js,wasm,'']
                else:
                    scene=mode
                    count=int(r[mode+'_entered'])
                    detail=['','',count]
                key=project,r['dll'],r['api'],scene
                ref=expected.pop(key,0)
                if min(n for n in detail if n!='')<0 or bool(count)!=bool(ref):
                    raise ValueError(('changed scene coverage',key,ref,count))
                if count!=ref:
                    writer.writerow([*key,ref,count,count-ref,*detail])
                    totals[scene]+=1
    if expected:
        raise ValueError(('missing instrumented imports',list(expected)[:3]))
    return totals
