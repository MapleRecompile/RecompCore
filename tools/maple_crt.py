"""Bind the tested XP CRT extensions after the MSVC and C declarations."""
DTOR='??1type_info@@UAE@XZ'
BOTH={
    DTOR:('destroy_type',0,'void','invalid descriptor rejected','ECX descriptor, cached name release and empty cache.'),
    '?terminate@@YAXXZ':('fatal',0,'void','guest exit','Default termination only. Simulated guest ExitProcess(3).'),
    '_purecall':('fatal',0,'int','guest exit','Default pure virtual failure only. Simulated guest ExitProcess(3).'),
}
CASES={(dll,key):case for dll in ('msvcrt.dll','msvcr71.dll') for key,case in BOTH.items()}
CASES.update({
    ('msvcr71.dll','__security_error_handler'):('fatal',2,'void','guest exit','Default fatal path, opaque data untouched. Simulated guest ExitProcess(3).'),
    ('msvcr71.dll','_callnewh'):('call_new_handler',1,'int','zero if absent or declined','VC71 callback exchange, unsigned size, signed result, clear and reinstall. Simulated guest callback.'),
    ('msvcrt.dll','div'):('divide',2,'div_t','invalid division rejected','Signed quotient in EAX and remainder in EDX, including negative operands.'),
    ('msvcrt.dll','_mbsstr'):('find_bytes',2,'unsigned char *','NULL','Default C locale byte strings, empty, high bytes and missing matches.'),
})


def attach(rows,evidence):
    if not evidence.get('legacy'):raise ValueError('missing CRT execution')
    pending=set(CASES)
    for row in rows:
        key=row['dll'],row['api']
        if row['project']!='ReMaple' or key not in CASES:continue
        handler,n,result,error,scope=CASES[key]
        handler='guest_crt::'+handler
        bindings=row.get('project_bindings',[])
        method=key[1]==DTOR
        if (key not in pending or len(bindings)!=1 or bindings[0].get('source')!='runtime/startup.cpp'
                or bindings[0].get('handler')!=handler or bindings[0].get('arguments')!=('0' if method else 'ARGC_CDECL')
                or row.get('status') in ('conflict','stub') or not row.get('owners') or not row.get('declaration')
                or row.get('convention')!=('thiscall' if method else 'cdecl') or row.get('words')!=n
                or row.get('argument_bits')!=[32]*n or row.get('returns') not in ((None,result) if key[1] in ('_purecall','__security_error_handler','_callnewh') else (result,))
                or any(row.get(k) for k in ('calls','isolated','abi_only','duplicate','opt_in'))):
            raise ValueError('unexpected legacy CRT binding '+str(key))
        pending.remove(key)
        row.update(returns=result,error=error,thread='guest',browser='none',blocking=None if key[1]=='_callnewh' else False,
                   isolated='legacy::'+handler,scope=scope,crt_location='runtime/guest_crt.hpp::'+handler)
    if pending:raise ValueError('missing CRT extensions '+str(sorted(pending)))


def attach_nomemory(rows,evidence):
    matches=[r for r in rows if (r['project'],r['dll'],r['api'])==
             ('ReMaple','msvcp71.dll','?_Nomemory@std@@YAXXZ')]
    if len(matches)!=1 or not all(evidence.get(s) for s in ('legacy','nomemory','unwind')):
        raise ValueError('incomplete VC71 allocation evidence')
    row=matches[0]
    if (row.get('owners')!=['WzFlashRenderer.dll'] or row.get('convention')!='cdecl'
            or row.get('declaration')!='llvm-undname i686 cdecl/0' or row.get('returns')!='void'
            or row.get('words')!=0 or row.get('argument_bits')!=[]
            or row.get('status') in ('conflict','stub')
            or any(row.get(k) for k in ('calls','isolated','abi_only','project_bindings','duplicate','guest_export'))):
        raise ValueError('unexpected VC71 allocation entry')
    row.update(crt_location='generated/crt_cpp.cpp::string_error<Allocation>',
               isolated='nomemory::string_error<Allocation>',error='noncontinuable C++ throw',
               thread='guest',browser='none',blocking=None,
               scope='Generated VC71 registration, bad_alloc and exception RTTI, base copy, nested storage and cleanup. Simulated throw boundary, not a live out-of-memory condition.')
