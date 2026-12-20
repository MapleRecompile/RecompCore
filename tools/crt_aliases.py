"""Bind exercised VC8 macro registrations to the two legacy alias lists."""

# Source, macro, function, cdecl slots, return type, tested behavior.
VARARGS={'sprintf':2,'fprintf':2,'sscanf':2,'_snprintf':3}
LEGACY=('floor','sqrt','_finite','_onexit','sprintf')
ERRORS={
    'exit':'guest process exit',
    'sprintf':'invalid address rejected','_snprintf':'-1 on truncation','_vsnprintf':'-1 on truncation',
    'fprintf':'-1 on write failure','sscanf':'assignment count or EOF','getenv':'NULL if absent',
    '_onexit':'invalid address rejected','realloc':'NULL and errno on failure',
    '??3@YAXPAX@Z':'NULL ignored','??_V@YAXPAX@Z':'NULL ignored',
}
ENTRIES={
    'exit':('startup','E','exit_<>',1,'void','LIFO _onexit cleanup and status forwarded to simulated ExitProcess.'),
    'sprintf':('stdio','E','string_print<false>',None,'int','Stack varargs, guest string, padded hex and negative decimal.'),
    '_snprintf':('stdio','E','string_print<false, false, 1>',None,'int','No NUL on exact fit, bounded truncation.'),
    '_vsnprintf':('stdio','E','string_print<false, true, 1>',4,'int','Guest va_list, NUL on fit and null length probe.'),
    'fprintf':('stdio','E','file_print<false, false, true>',None,'int','Binary stream bytes, position and closed stream.'),
    'sscanf':('stdio','E','scan_<>',None,'int','Width-limited string, hex, signed integer and mismatch.'),
    'getenv':('startup','E','getenv_<>',1,'pointer','Synthetic environment, case folding, cached guest pointer and missing name.'),
    '_onexit':('startup','E','onexit_',1,'pointer','Register two functions, simulated LIFO callbacks on explicit cexit, no automatic teardown check.'),
    'realloc':('core',None,'realloc_',2,'pointer','Moving test heap, NULL, growth, overflow, zero size and invalid pointer.'),
    '??3@YAXPAX@Z':('cpp',None,'delete_',1,'void','Scalar delete on test heap, NULL ignored.'),
    '??_V@YAXPAX@Z':('cpp',None,'delete_',1,'void','Array delete on test heap, NULL ignored.'),
    'tolower':('startup','E','lower_<>',1,'int','ASCII lower and EOF preservation.'),
    'toupper':('startup','E','upper_<>',1,'int','ASCII upper and high byte in C locale.'),
    '_stricmp':('strings','CRT','compare<1, true>',2,'int','C locale mixed-case equality.'),
    'strncmp':('strings','CRT','compare<1, false, true>',3,'int','Bounded prefix, NUL difference and zero count.'),
    'strncpy':('strings','CRT','copy<1, true>',3,'pointer','NUL padding, truncation, range rejection.'),
    'strstr':('strings','CRT','substring<1>',2,'pointer','Substring offset, empty needle and no match.'),
    '_finite':('math','C','classification<0>',2,'int','Double word order, finite, infinity and NaN.'),
    'floor':('math','U','Floor',2,'double','Negative fraction rounded down in ST(0).'),
    'ceil':('math','U','Ceil',2,'double','Negative fraction rounded up in ST(0).'),
    'sqrt':('math','U','Sqrt',2,'double','Root in ST(0), invalid flag and simulated domain errno.'),
    'atof':('math','C','strtod_<false, false>',1,'double','Signed exponent with trailing text in ST(0).'),
    'strtod':('math','C','strtod_<>',2,'double','End pointer, no digits and simulated range errno.'),
    'fopen':('stdio','E','fopen_<>',2,'FILE*','Binary, text and bad modes on private files.'),
    'fread':('stdio','E','transfer<true, true>',4,'size_t','Short final element, zero size, CRLF and Ctrl-Z.'),
    'fclose':('stdio','E','close_<true>',1,'int','Descriptor release and duplicate close.'),
    'fseek':('stdio','E','seek_<true>',3,'int','Negative end-relative offset, rewind and bad origin.'),
    'ftell':('stdio','E','seek_<true, false, true>',1,'long','Binary positions and closed stream.'),
    'fwrite':('stdio','E','transfer<false, true>',4,'size_t','Binary elements and failed read-only write.'),
    'fputs':('stdio','E','fputs_',2,'int','Guest bytes excluding NUL and closed stream.'),
    'clearerr':('stdio','E','clear_',1,'void','Reset EOF and write error independently.'),
}


def attach_crt_aliases(rows,runtime,kit,exercised):
    if not {'registration','io'}<=exercised.keys():
        raise ValueError('missing CRT alias evidence')
    sources={}
    for name in ('startup','strings','math','stdio','core','cpp'):
        source='crt_'+name+'.cpp'
        data=(kit/source).read_bytes()
        if data!=(runtime/source).read_bytes():
            raise ValueError('CRT source mismatch '+source)
        sources[name]=data.decode()
    pending={('msvcr71.dll',name) for name in ENTRIES if name!='sqrt'}
    pending.update(('msvcrt.dll',name) for name in LEGACY)
    for row in rows:
        key=row['dll'],row['api']
        if row['project']!='ReMaple' or key not in pending:
            continue
        dll,api=key
        src,macro,handler,width,result,scope=ENTRIES[api]
        bindings=row.get('project_bindings',[])
        table='vc71_crt' if dll=='msvcr71.dll' else 'media_crt'
        bits=[64] if api in ('floor','ceil','sqrt','_finite') else [32]*VARARGS.get(api,width)
        entry=(f'{macro}("{api}", {handler})' if macro else
               '{"msvcr80.dll", "'+api+'", ARGC_CDECL, '+handler+'}')
        if (len(bindings)!=1 or bindings[0].get('table')!=table
                or bindings[0].get('alias_of')!='msvcr80.dll!'+api
                or row.get('duplicate') or row.get('status') in ('stub','conflict')
                or row.get('convention')!='cdecl' or row.get('words')!=width
                or row.get('argument_bits')!=bits or row.get('returns')!=result
                or sources[src].count(entry)!=1):
            raise ValueError('unexpected CRT alias '+str(key))
        if macro=='U':
            handler='unary<Unary::'+handler+'>'
        io=src=='stdio' and api not in ('sprintf','_snprintf','_vsnprintf','sscanf')
        if api in ERRORS:
            row['error']=ERRORS[api]
        suite='registration + io' if io or api in ERRORS else 'registration'
        row.update(isolated=suite+'::crt::'+handler,scope=scope,
                   crt_location='runtime/crt_'+src+'.cpp::'+handler,
                   blocking=None if api=='exit' else io and api not in ('clearerr','ftell'),
                   browser='filesystem' if io else 'none',thread='guest')
        pending.remove(key)
    if pending:
        raise ValueError('missing CRT aliases '+str(sorted(pending)))
