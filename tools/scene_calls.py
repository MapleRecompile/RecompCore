"""Convert ReBF2 probe JSON and ReMaple S8 counters to api_matrix event JSONL."""
import argparse
import json
from pathlib import Path
import re


def events(bf, maple):
    probe = json.loads(bf.read_text())
    calls = probe['calls']
    log = maple.read_text()
    scene='archived-s8'
    if maple.suffix=='.json':
        scene='chrome-offline'
        groups=json.loads(log)
        if any(type(n) is not int or n<1 or n>100000 for n in groups.values()) or sum(groups.values())>100000:
            raise ValueError('invalid log counts')
        log='\n'.join(line for line,n in groups.items() for _ in range(n))
    hits = re.findall(r'^S8_API (\S+) (\d+)$',log,re.M)
    totals = re.findall(r'^S8_BOUNDARY imports=(\d+)',log,re.M)
    if not hits or not totals or sum(int(n) for _,n in hits)!=int(totals[-1]):
        raise ValueError('incomplete S8 report')
    for item in probe.get('resolutions', []):
        yield dict(item, project='ReBF2', scene='node-startup', count=1)
    for dll, api, found in re.findall(r'^S11_RESOLVE ([^!\s]+)!(\S+) ([01])$', log, re.M):
        yield dict(project='ReMaple', scene=scene, dll=dll, api=api, found=found=='1', count=1)
    for project, scene, rows in [('ReBF2','node-startup',calls.items()),('ReMaple',scene,hits)]:
        for key, count in rows:
            dll,api = key.split('!',1)
            if api.isdecimal():
                api = '#'+api
            elif re.fullmatch('ord[0-9]+',api):
                api = '#'+api[3:]
            yield dict(project=project,scene=scene,dll=dll,api=api,count=int(count))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bf',type=Path)
    parser.add_argument('maple',type=Path)
    args=parser.parse_args()
    for row in events(args.bf,args.maple):
        print(json.dumps(row))
