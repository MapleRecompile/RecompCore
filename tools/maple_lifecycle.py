"""Promote only matched dynamic guest exports with executed behavior evidence."""
import json

from tools import maple_taskmem,maple_pcom

CASES={
    'ZtlTaskMemAllocImp':(1,90,'pointer','Four size classes, free-list reuse and exhaustion of the first 16-byte pool.'),
    'ZtlTaskMemFreeImp':(1,94,'void','Null, pooled and direct releases, including complemented size headers.'),
    'ZtlTaskMemReallocImp':(2,15,'pointer','Null allocation, unchanged pointer on shrink or zero size, growth with byte preservation.'),
    'PcInitModule':(0,3,'HRESULT','Path lookup failure, bare filename initialization and repeated initialization.'),
    'PcFreeUnusedLibraries':(0,3,'void','Empty cache, empty buckets and a busy library retained after simulated S_FALSE.'),
    'PcTermModule':(0,2,'void','Recursive lock, simulated root Release and repeated termination with empty cache.'),
}
CALLBACKS={'PcFreeUnusedLibraries':'DllCanUnloadNow','PcTermModule':'root Release and library cleanup'}


def attach(rows,suite,report):
    task=suite is maple_taskmem
    names=set(suite.NAMES if task else suite.ENTRIES)
    if set(report['images'])!={suite.DLL} or set(report['results'])!=names:
        raise ValueError('incomplete lifecycle evidence')
    for row in rows:
        api=row['api']
        if row['project']!='ReMaple' or row['dll']!=suite.DLL or api not in CASES:continue
        if (api not in names or row.get('guest_export')!='guest export '+suite.DLL+'!'+api
                or not row.get('resolved') or row.get('status') in ('stub','conflict')
                or any(row.get(k) for k in ('owners','calls','absent','project_bindings','candidate',
                                            'duplicate','implementation','isolated','abi_only','returns','argument_bits'))):
            raise ValueError('unexpected lifecycle export '+api)
        names.remove(api)
        width,count,result,scope=CASES[api]
        sample=report['results'][api]
        if sample['calls']!=count or type(sample['instructions']) is not int or sample['instructions']<=count:
            raise ValueError('invalid lifecycle execution '+api)
        if task:
            faults=sample.get('access_violations')
            if type(faults) is not int or faults!=dict(zip(maple_taskmem.NAMES,(2,0,1)))[api]:
                raise ValueError('missing task memory fault checks '+api)
            if (row.get('convention')!='stdcall' or row.get('words')!=width or
                    row.get('declaration')!='i386 stack reads + callee cleanup'):
                raise ValueError('unexpected allocator ABI '+api)
            scope+=' Simulated process heap and uncontended lock.'
            if result!='void':
                scope+=' HeapAlloc returns NULL on a 516-byte request. Generated guest dispatches a write access violation before changing the old block or heap. No application recovery claimed.'
            if api=='ZtlTaskMemAllocImp':
                scope+=' Also checks the first pooled allocation failure.'
            error='not applicable' if result=='void' else 'guest SEH 0xc0000005 on allocation failure'
        else:
            if (row.get('convention') or row.get('words') is not None or
                    row.get('declaration')!='i386 plain RET, no proven stack inputs, convention unresolved'):
                raise ValueError('unexpected lifecycle ABI '+api)
            # Plain RET is identical for cdecl and stdcall with no stack arguments.
            row.update(convention='cdecl',words=0,declaration='i386 no-argument caller and plain RET, cdecl/0 equivalent to stdcall/0')
            scope+=' Single guest thread, simulated module path and callbacks. No actual DLL unload.'
            error='failed HRESULT' if result=='HRESULT' else 'result ignored by caller'
        row.update(isolated='maple_taskmem.cpp' if task else 'maple_pcom.cpp',
                   scope=scope,argument_bits=[32]*width,returns=result,error=error,
                   thread='guest',browser='none',blocking=None if api in CALLBACKS else True)
    if names:raise ValueError('missing lifecycle exports '+str(sorted(names)))


def verify(rows,project,baseline):
    for suite,label in [(maple_taskmem,'taskmem'),(maple_pcom,'pcom')]:
        report=suite.run(project)
        if report!=json.loads((baseline/f'maple-{label}.json').read_text()):
            raise ValueError('changed translated guest evidence '+label)
        attach(rows,suite,report)
