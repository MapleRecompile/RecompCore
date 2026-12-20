"""Compare like-for-like raw timings. Input JSON has scenario, environment and runs."""
import argparse
import json
import math
from pathlib import Path
from statistics import median, fmean


def metrics(data):
    if len(data['runs']) < 5:
        raise ValueError('at least five measured runs per variant required')
    rows=[]
    for run in data['runs']:
        frames=sorted(run['frame_ms'],reverse=True)
        if not frames or any(not math.isfinite(t) or t<=0 for t in frames):
            raise ValueError('invalid frame time')
        if sum(frames)<120000:
            raise ValueError('need 120 measured seconds, excluding warmup')
        rows.append(dict(fps=1000/fmean(frames),low=1000/fmean(frames[:math.ceil(len(frames)*.01)]),
                         startup_ms=run['startup_ms'],peak_bytes=run['peak_bytes'],wasm_bytes=run['wasm_bytes']))
    if any(not math.isfinite(n) or n<=0 for row in rows for n in row.values()):
        raise ValueError('invalid measurement')
    return {k:median(row[k] for row in rows) for k in rows[0]}


def compare(before,after):
    for key in ('scenario','environment'):
        if not before[key] or before[key]!=after[key]:
            raise ValueError('unmatched '+key)
    a,b=metrics(before),metrics(after)
    ratios={k:b[k]/a[k] for k in a}
    failed=[k for k,v in ratios.items() if (v<.97 if k=='fps' else v<.95 if k=='low' else v>1.05)]
    return dict(before=a,after=b,ratios=ratios,failed=failed)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files',nargs=2,type=Path)
    report=compare(*(json.loads(p.read_text()) for p in parser.parse_args().files))
    print(json.dumps(report,indent=2))
    raise SystemExit(bool(report['failed']))
