"""Bind exercised VC8 macro registrations to the two legacy alias lists."""

# Source, macro, function, cdecl slots, return type, tested behavior.
ENTRIES={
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
    for name in ('startup','strings','math','stdio'):
        source='crt_'+name+'.cpp'
        data=(kit/source).read_bytes()
        if data!=(runtime/source).read_bytes():
            raise ValueError('CRT source mismatch '+source)
        sources[name]=data.decode()
    pending={('msvcr71.dll',name) for name in ENTRIES if name!='sqrt'}
    pending.update(('msvcrt.dll',name) for name in ('floor','sqrt','_finite'))
    for row in rows:
        key=row['dll'],row['api']
        if row['project']!='ReMaple' or key not in pending:
            continue
        dll,api=key
        src,macro,handler,width,result,scope=ENTRIES[api]
        bindings=row.get('project_bindings',[])
        table='vc71_crt' if dll=='msvcr71.dll' else 'media_crt'
        bits=[64] if api in ('floor','ceil','sqrt','_finite') else [32]*width
        if (len(bindings)!=1 or bindings[0].get('table')!=table
                or bindings[0].get('alias_of')!='msvcr80.dll!'+api
                or row.get('duplicate') or row.get('status') in ('stub','conflict')
                or row.get('convention')!='cdecl' or row.get('words')!=width
                or row.get('argument_bits')!=bits or row.get('returns')!=result
                or sources[src].count(f'{macro}("{api}", {handler})')!=1):
            raise ValueError('unexpected CRT alias '+str(key))
        if macro=='U':
            handler='unary<Unary::'+handler+'>'
        io=src=='stdio'
        suite='registration + io' if io else 'registration'
        row.update(isolated=suite+'::crt::'+handler,scope=scope,
                   crt_location='runtime/crt_'+src+'.cpp::'+handler,
                   blocking=io and api not in ('clearerr','ftell'),
                   browser='filesystem' if io else 'none',thread='guest')
        pending.remove(key)
    if pending:
        raise ValueError('missing CRT aliases '+str(sorted(pending)))
