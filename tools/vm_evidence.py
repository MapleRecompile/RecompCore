"""Check paired offline and in-world VirtualAlloc records without comparing frame timing."""
import re
from tools.maple_calls import ROUTES


def allocations(lines):
    result=[]
    for line in lines:
        if not re.fullmatch(r'S11_STACK VM VirtualAlloc(?: [0-9a-f]{8}){9}',line):
            raise ValueError('unexpected VM record')
        result.append([int(n,16) for n in line.split()[3:]])
    if len(result)!=2:
        raise ValueError('expected one reservation and one commit')
    reserve,commit=result
    base=reserve[4]
    if (not base or base%65536 or base+1048576>2**32 or not reserve[0] or reserve[0]!=commit[0]
            or any(not row[1] or row[1]%4 or row[2]!=row[3] for row in result)
            or reserve[5:]!=[0,1048576,0x2000,4]
            or commit[4:]!=[base,base,32768,0x1000,4]):
        raise ValueError('unexpected VM transition')


def validate(data):
    allocations(data['offline'])
    builds=data['audio']['builds']
    if (set(builds)!={'candidate','reference'} or len(set(builds.values()))!=2
            or any(not re.fullmatch('[0-9a-f]{64}',v) for v in builds.values())):
        raise ValueError('invalid VM pair')
    for scene,states in ROUTES.items():
        report=data[scene]
        if report['builds']!=builds:
            raise ValueError('VM links changed between routes')
        for mode in ('cold','warm'):
            sample=report[mode]
            if sample['reference']['vm']!=sample['candidate']['vm']:
                raise ValueError('VM state differs '+scene+' '+mode)
            allocations(sample['candidate']['vm'])
            changes=sample.get('frequency_changes')
            if type(changes) is not int or changes<0:
                raise ValueError('invalid frequency change count')
            for side in builds:
                frames=sample[side]['frames']
                total=sample[side].get('total')
                if (set(frames)!=set(states.split()) or len(set(frames.values()))<2 or
                        any(not re.fullmatch('[0-9a-f]{64}',v) for v in frames.values())
                        or type(total) is not int or total<max(changes,len(sample[side]['vm']))):
                    raise ValueError('incomplete VM replay '+scene+' '+mode)
            if not changes and sample['reference']['total']!=sample['candidate']['total']:
                raise ValueError('inconsistent VM call totals')
            if sample['delta']!={'calls':[],'resolved':[],'absent':[]}:
                raise ValueError('VM API sets differ '+scene+' '+mode)
