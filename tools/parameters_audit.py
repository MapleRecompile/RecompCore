"""Test the virtual desktop actions on a private BF2 startup before changing the default."""
from collections import Counter
import hashlib
import json
if __package__:
    from .sync_web import render
else:
    from sync_web import render


def stage(boot):
    switch='options.coreSystemParameters===true'
    if boot.count(render('system_parameters'))!=1 or boot.count(switch)!=1:
        raise ValueError('unexpected system parameters binding')
    return boot.replace(switch,'true')


def instrument(audit):
    start='        const h=createHash'
    end="            globalThis.audit.push([key,h.digest('hex')])"
    if audit.count(start)!=1 or audit.count(end)!=1:
        raise ValueError('system parameter audit hook mismatch')
    # Keep the original digest intact. Separately account for volatile registers, flags and
    # LastError so changes to other registers or output remain detectable.
    audit=audit.replace('h.update(', 'both(')
    marker="        const h=createHash('sha256')"
    return audit.replace(marker,marker+'''
        if(cpuBytes.byteOffset!==r.byteOffset)throw Error('unexpected EAX location')
        const rest=createHash('sha256'),effects=[]
        function both(data){h.update(data);rest.update(data)}
        const prior=get(teb+52)
''').replace('both(cpuBytes)', '''h.update(cpuBytes)
            rest.update(cpuBytes.subarray(12,36))
            rest.update(cpuBytes.subarray(68))
            effects.push(r[0],r[1],r[2],get(teb+52),...new Uint32Array(cpuBytes.buffer,cpuBytes.byteOffset+36,8))
            rest.update(JSON.stringify([threads.id,threads.blocked,get(teb+0x400)]))''').replace(
            'both(JSON.stringify([threads.id,','h.update(JSON.stringify([threads.id,').replace(
            end,'''            const item=[key,h.digest('hex'),rest.digest('hex'),effects]
            if(name==='SystemParametersInfoA'){
                const fields=[]
                if(c && a!==8193)for(let i=0;i<(b||4);i+=4)fields.push(get(c+i))
                item.push({action:a,size:b,flags:d,prior,result,error:get(teb+52),fields})
            }
            globalThis.audit.push(item)''')


def compare(old,current,candidate,wasm):
    if not old or current!=old:
        raise ValueError('system parameter control changed')
    def digest(rows):
        return hashlib.sha256(json.dumps([r[:2] for r in rows],separators=(',',':')).encode()).hexdigest()
    changes=[]
    actions=[]
    reasons=Counter()
    names=[k+'_'+direction for direction in ('in','out') for k in
           ('eax','ecx','edx','error','cf','zf','sf','of','pf','af','df','misc')]
    for i,(a,b) in enumerate(zip(old,candidate,strict=True)):
        if a[0]!=b[0]:
            raise ValueError(('changed import order',i,a[0],b[0]))
        if len(a)==5:
            x,y=a[4],b[4]
            if ((x['result'],x['error'])!=(0,50) or y['result']!=1 or y['error']!=y['prior']
                    or any(x[k]!=y[k] for k in ('action','size','flags'))):
                raise ValueError(('unexpected parameters',i,x,y))
            actions.append(dict(index=i,before=x,after=y))
        if a!=b:
            if a[2]!=b[2]:
                raise ValueError(('additional CPU or buffer difference',i,a[0]))
            diff=[field for field,x,y in zip(names,a[3],b[3],strict=True) if x!=y]
            if not diff or ('eax_out' in diff and len(a)!=5):
                raise ValueError(('unexpected result',i,a[0],diff))
            reasons['+'.join(diff)]+=1
            changes.append([i,a[0]])
    if [v['after']['action'] for v in actions]!=[58,52,50,94,16,59,53,51,8193]:
        raise ValueError('different startup parameters')
    return dict(wasm=wasm,control=digest(old),candidate=digest(candidate),total=len(old),
                actions=actions,fields=reasons,changed=len(changes),first=changes[:15])


def verify(data,frozen):
    if (data['control']!=frozen['trace'] or data['wasm']!=frozen['wasm']
            or data['candidate']==data['control'] or data['total']!=sum(frozen['checked'].values())+sum(frozen['resumed'].values())):
        raise ValueError('incorrect desktop reference')
    actions=data['actions']
    if [r['after']['action'] for r in actions]!=[58,52,50,94,16,59,53,51,8193]:
        raise ValueError('incorrect action order')
    for item in actions:
        x,y=item['before'],item['after']
        action=y['action']
        size=24 if action in (50,51) else 8 if action in (58,59,52,53) else 0
        expected=[size,2]+[0]*(size//4-2) if size else ([] if action==8193 else [0])
        if (x['action']!=action or x['size']!=size or y['size']!=size
                or x['flags']!=y['flags'] or y['flags']!=(3 if action==8193 else 0)
                or (x['result'],x['error'])!=(0,50) or y['result']!=1 or y['prior']!=y['error']
                or y['fields']!=expected):
            raise ValueError('unexpected virtual desktop output')
    allowed={'eax_in','eax_out','zf_in','zf_out','pf_in','pf_out','error_in','error_out'}
    reasons=data['fields']
    if (sum(reasons.values())!=data['changed'] or any(type(n) is not int or n<=0 for n in reasons.values())
            or any(set(group.split('+'))-allowed for group in reasons)
            or sum(n for group,n in reasons.items() if 'eax_out' in group)!=len(actions)):
        raise ValueError('unexplained desktop differences')
