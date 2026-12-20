"""Guest exception dispatch evidence, including nonlocal transfers."""
import re

VC='msvcr71.dll!'
KERNEL='kernel32.dll!'
SET=KERNEL+'SetUnhandledExceptionFilter'
SCOPE={
    SET:(1,2,'Process-wide filter swap, worker visibility and restore.'),
    KERNEL+'UnhandledExceptionFilter':(1,2,'Default headless result and stdcall guest filter on a worker.'),
    VC+'_XcptFilter':(2,2,'Default delegation to the top-level filter. No installed signal handlers.'),
    VC+'__CppXcptFilter':(2,2,'VC exception delegation and non-C++ continue-search result.'),
    VC+'_local_unwind2':(2,1,'Partial SEH3 unwind to a specified scope, published state and caller EBP.'),
    VC+'_CxxThrowException':(2,14,'VC71 record, SEH3 and typed transfers, destructor and uncaught exit. No rethrow.'),
}
for dll in (VC,'msvcrt.dll!'):
    SCOPE[dll+'_except_handler3']=(4,3,'SEH3 filters, exception pointers, EBP and nested finally actions. Simulated funclets.')
    SCOPE[dll+'__CxxFrameHandler']=(4,8,'FuncInfo in EAX, cleanup, typed value/reference, virtual base, copy and catch-all fallback. Simulated funclets.')


def attach(rows,sample,wasm):
    report=sample['methods']
    if (sample['wasm']!=wasm or set(report)!=set(SCOPE)
            or not re.fullmatch('[0-9a-f]{64}',sample['trace'])):
        raise ValueError('invalid SEH dispatch report')
    pending=set(SCOPE)
    for row in rows:
        key=row['dll']+'!'+row['api']
        if row['project']!='ReBF2' or key not in pending:
            continue
        words,count,scope=SCOPE[key]
        cc='stdcall' if key.startswith(KERNEL) or key==VC+'_CxxThrowException' else 'cdecl'
        if (row.get('candidate')!='web/boot.mjs' or not row['owners']
                or row.get('convention')!=cc or row.get('words')!=words
                or row.get('argument_bits')!=[32]*words or row.get('abi_only')
                or row.get('status') in ('stub','conflict') or row.get('duplicate')
                or report[key]!={'words':words,'count':count}):
            raise ValueError('invalid SEH binding '+key)
        previous=row.get('isolated','')
        if (key==SET and not previous.startswith('kernel_dispatch.mjs')) or (key!=SET and previous):
            raise ValueError('unexpected prior SEH evidence '+key)
        row.update(isolated=(previous+' + ' if previous else '')+f'seh_dispatch.mjs ({count})',scope=scope)
        if row['api']=='__CxxFrameHandler':
            row['declaration']+=' FuncInfo=EAX'
        pending.remove(key)
    if pending:
        raise ValueError('missing SEH entries '+str(pending))
