"""Validate keyboard delivery independently of optional character translation."""
from collections import Counter


IMPORTS={
    'GetKeyboardLayout':('USER32.dll',1),
    'GetKeyboardState':('USER32.dll',1),
    'MapVirtualKeyExA':('USER32.dll',3),
    'ToAsciiEx':('USER32.dll',3),
    'sqrt':('MSVCR71.dll',1),
}


def delivery(sample,counts):
    trace=sample['trace']
    stats=sample['keyboard']
    if not isinstance(trace,list) or not 0<len(trace)<=512:
        raise ValueError('invalid input trace length')
    for k in ('queued','read','dropped','polls'):
        if type(stats.get(k)) is not int or stats[k]<0:
            raise ValueError('invalid device totals')
    if stats['read']+stats['dropped']>stats['queued']:
        raise ValueError('inconsistent device totals')
    previous=sequence=0
    observed=Counter()
    edges=[]
    reads=[]
    messages=[]
    for frame,kind,*values in trace:
        if type(frame) is not int or frame<previous:
            raise ValueError('invalid input frame')
        previous=frame
        if kind in ('keydown','keyup'):
            if len(values)!=1 or values[0] not in ('KeyW','Escape'):
                raise ValueError('unexpected keyboard code')
            edges.append((frame,values[0],kind=='keydown'))
            continue
        if not all(type(x) is int and 0<=x<=0xffffffff for x in values):
            raise ValueError('invalid trace word')
        if kind in IMPORTS:
            if len(values)!=IMPORTS[kind][1] or not values[-1]:
                raise ValueError('invalid call site')
            observed[kind]+=1
        elif kind=='buffer':
            scan,value,peek,seq=values
            if scan not in (1,17) or value not in (0,128) or peek>1 or seq<=sequence:
                raise ValueError('invalid buffered input')
            if not peek:
                sequence=seq
                reads.append((frame,'KeyW' if scan==17 else 'Escape',bool(value)))
        elif kind=='message':
            msg,vk,removed=values
            if msg not in (256,257) or vk not in (27,87) or removed>1:
                raise ValueError('invalid keyboard message')
            if removed:
                messages.append((frame,'KeyW' if vk==87 else 'Escape',msg==256))
        elif kind!='state' or len(values)!=1 or values[0]>3:
            raise ValueError('unknown input record')
    for api,(dll,_) in IMPORTS.items():
        if observed[api]!=counts.get(dll+'!'+api,0):
            raise ValueError('trace count mismatch '+api)
    if len(reads)>stats['read']:
        raise ValueError('device read count mismatch')
    return dict(edges=edges,reads=reads,messages=messages)


def checked_walk(sample,counts):
    result=delivery(sample,counts)
    def walk(name):
        return [(frame,down) for frame,code,down in result[name] if code=='KeyW']
    events=walk('edges')
    reads=walk('reads')
    if [v for _,v in events]!=[True,False] or [v for _,v in reads]!=[True,False]:
        raise ValueError('missing movement transition')
    if not 0<events[0][0]<=reads[0][0]<events[1][0]<=reads[1][0]:
        raise ValueError('movement not read while held')
    return result


def route_sites(data,modules):
    """Return caller module and RVA when an observed return PC has one owner."""
    import re
    ranges=[(name,int(start),int(size)) for name,start,size in re.findall(
        r'\{"([^"]+)", (\d+), (\d+), \d+, imports_\d+,',modules)]
    if set(data['input'])!={'cold','warm'} or type(data['sync_input']) is not bool:
        raise ValueError('incomplete input observations')
    sites={}
    for mode,sample in data['input'].items():
        events=checked_walk(sample,data['calls'][mode])
        if sample['keyboard']['dropped']:
            raise ValueError('dropped keyboard input')
        edges=[(key,down) for _,key,down in events['edges']]
        expected=[(key,down) for key in ('Escape','KeyW','Escape') for down in (True,False)]
        if edges[:6]!=expected:
            raise ValueError('missing join, walk or pause')
        for channel in ('messages','reads'):
            if [(key,down) for _,key,down in events[channel]]!=edges or any(
                    observed[0]<sent[0] for observed,sent in zip(events[channel],events['edges'])):
                raise ValueError('inconsistent '+channel+' delivery')
        first=events['reads'][0][0]
        pause=events['reads'][4][0]
        for frame,kind,*values in sample['trace']:
            if kind not in IMPORTS:
                continue
            pc=values[-1]
            owner=[(name,pc-start) for name,start,size in ranges if start<=pc<start+size]
            if len(owner)!=1 or sites.setdefault(kind,owner[0])!=owner[0]:
                raise ValueError('unexpected caller '+kind)
            if kind=='sqrt':
                if frame<pause:
                    raise ValueError('sqrt before pause input')
            elif frame!=first:
                raise ValueError('keyboard translation outside join')
            elif kind=='MapVirtualKeyExA' and values[:2]!=[1,1]:
                raise ValueError('unexpected join scan code')
            elif kind=='ToAsciiEx' and values[:2]!=[27,1]:
                raise ValueError('unexpected join virtual key')
    return sites


def attach_sites(rows,sites):
    pending=set(IMPORTS)
    for row in rows:
        api=row['api']
        if row['project']!='ReBF2' or api not in pending or row['dll']!=IMPORTS[api][0].lower():
            continue
        module,rva=sites[api]
        if module not in row['owners'] or not row.get('scope'):
            raise ValueError('missing caller declaration '+api)
        phase='after pause input' if api=='sqrt' else 'at first Escape read'
        row['scope']+=f' bf-oman-input.json return PC {module}+0x{rva:x} {phase}.'
        pending.remove(api)
    if pending:
        raise ValueError('missing observed input rows '+str(pending))


def join_order(sample):
    """Trace order resolves a make read and a release on the same frame."""
    order=[]
    for _,kind,*args in sample['trace']:
        if kind in ('keydown','keyup') and args==['Escape']:
            order.append(kind)
        elif kind=='buffer' and args[0]==1 and not args[2]:
            order.append('make' if args[1] else 'break')
        if len(order)==4:
            break
    if order==['keydown','make','keyup','break']:
        return 'held'
    if order==['keydown','keyup','make','break']:
        return 'released'
    raise ValueError('invalid join input order')


def compare_join(reference,control,candidate):
    """Check the two input schedules separately, with identical coverage criteria."""
    from tools.game_calls import compare_rounds,round_differences
    if control.get('sync_input') is not True or candidate.get('sync_input') is not False:
        raise ValueError('mismatched join schedules')
    changes=round_differences(reference,control)
    compare_rounds(reference,candidate)
    keys={dll+'!'+api for api,(dll,_) in IMPORTS.items() if api!='sqrt'}
    for mode in ('cold','warm'):
        if changes[mode]['added'] or set(changes[mode]['missing'])!=keys:
            raise ValueError('unexpected join control coverage')
        for data,expected in ((control,'released'),(candidate,'held')):
            sample=data['input'][mode]
            result=checked_walk(sample,data['calls'][mode])
            if join_order(sample)!=expected or sample['keyboard']['dropped']:
                raise ValueError('unexpected join delivery')
            if [(key,down) for _,key,down in result['reads'][:2]]!=[('Escape',True),('Escape',False)]:
                raise ValueError('missing join reads')
            if expected=='released' and result['reads'][0][0]!=result['reads'][1][0]:
                raise ValueError('expected both join reads on the same frame')
            if expected=='held' and result['reads'][0][0]>=result['reads'][1][0]:
                raise ValueError('expected separate join frames')


def check_registry_round(reference,run):
    stable={'ADVAPI32.dll!RegOpenKeyA','ADVAPI32.dll!RegOpenKeyExA',
            *('MSVCR71.dll!'+name for name in ('fopen','fclose','fread','fwrite','fputs'))}
    _check_mixed_round(reference,run,'registry or stream',stable,('held','released'))


def check_window_round(reference,run):
    stable={'USER32.dll!'+name for name in ('CreateWindowExA','GetFocus','SetForegroundWindow',
                                             'SetWindowPos','ShowWindow','UpdateWindow')}
    _check_mixed_round(reference,run,'window',stable,('released','held'))


def _check_mixed_round(reference,run,group,stable,orders):
    """Check each captured join order without relaxing the full parity gate."""
    from tools.game_calls import round_differences
    delta=round_differences(reference,run)
    if run.get('sync_input') is not False:
        raise ValueError('unexpected '+group+' round schedule')
    translation={dll+'!'+name for name,(dll,_) in IMPORTS.items() if name!='sqrt'}
    for mode,order in zip(('cold','warm'),orders,strict=True):
        sample=run['input'][mode]
        calls=run['calls'][mode]
        checked_walk(sample,calls)
        stats=sample['keyboard']
        if join_order(sample)!=order or stats['dropped'] or stats['queued']!=stats['read']:
            raise ValueError(group+' round keyboard delivery changed')
        if delta[mode]['added'] or set(delta[mode]['missing'])!=(translation if order=='released' else set()):
            raise ValueError(group+' round API set changed')
        if not stable<=calls.keys() or stable.intersection(delta[mode]['counts']):
            raise ValueError(group+' call count changed')


def join_translation(sample,counts):
    """Compare trace order, including key releases and reads within one frame."""
    delivered=checked_walk(sample,counts)
    trace=sample['trace']
    stats=sample['keyboard']
    if stats['dropped'] or stats['queued']!=stats['read']:
        raise ValueError('incomplete keyboard queue')
    edges=[(code,down) for _,code,down in delivered['edges']]
    expected=[('Escape',True),('Escape',False),('KeyW',True),('KeyW',False)]
    if edges[:4]!=expected or any([(code,down) for _,code,down in delivered[channel]]!=edges
                                  for channel in ('messages','reads')):
        raise ValueError('inconsistent join delivery')
    held=join_order(sample)=='held'
    down,up,walk=[i for i,row in enumerate(trace) if row[1] in ('keydown','keyup')][:3]
    press,release=[i for i,(_,kind,*args) in enumerate(trace)
                   if kind=='buffer' and args[0]==1 and not args[2]][:2]
    if release>=walk:
        raise ValueError('invalid join event order')
    events=[(i,row) for i,row in enumerate(trace) if row[1] in IMPORTS and row[1]!='sqrt']
    if events:
        if ([row[1] for _,row in events]!=['GetKeyboardLayout','GetKeyboardState','MapVirtualKeyExA','ToAsciiEx']
                or not press<events[0][0]<events[-1][0]<release
                or any(row[0]!=trace[press][0] for _,row in events)
                or events[2][1][2:4]!=[1,1] or events[3][1][2:4]!=[27,1]):
            raise ValueError('incomplete or unrelated character translation')
    return dict(down=trace[down][0],up=trace[up][0],read=trace[press][0],release=trace[release][0],
                held=held,translated=bool(events))


def join_report(base):
    """Group observed join key transitions without inferring events in untraced rounds."""
    import json
    from tools.game_calls import events,compare_rounds,validate_route_checks
    runs={}
    for name in ('input','input-sync','gdi','mapping','registry','route-checks','temp','window','join-two'):
        data=json.loads((base/f'bf-oman-{name}.json').read_text())
        list(events(data))
        if name=='input':
            wasm=data['wasm']
        if data['wasm']!=wasm or set(data['input'])!={'cold','warm'}:
            raise ValueError('incompatible join traces')
        duration=data.get('join_frames',1)
        if name=='join-two':
            if data['sync_input'] is not True or duration!=2:
                raise ValueError('missing synchronized two-frame trial')
            validate_route_checks(data['routeChecks'])
            compare_rounds(json.loads((base/'bf-oman-api.json').read_text()),data)
        for mode,sample in data['input'].items():
            row=join_translation(sample,data['calls'][mode])
            if data['sync_input'] and row['up']-row['down']!=duration:
                raise ValueError('join duration mismatch')
            if row['held']!=row['translated']:
                raise ValueError('join translation disagrees with key state '+name+'/'+mode)
            if name=='join-two' and not row['held']:
                raise ValueError('missing held-key observation')
            runs[name+'/'+mode]=dict(row,sync=data['sync_input'])
    return runs
