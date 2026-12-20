"""Evidence for data slots in the BF2 guest, separate from dispatcher calls."""
VC='msvcr71.dll!'
FLAG='Independent writable i386 flag, shared across importers of this CRT only.'
SLOTS={
    VC+'_HUGE':'Binary64 positive infinity in the pinned VC71 image and guest data slot.',
    VC+'_timezone':'Signed seconds west of UTC, reload from IST-5:30 to PST8.',
    VC+'_daylight':'Fixed-offset TZ has no daylight rule.',
    VC+'_tzname':'Stable standard and daylight buffers before and after _tzset.',
    VC+'_sys_nerr':'43 valid error indices in the locked VC71 image.',
    VC+'_sys_errlist':'All 43 strings and fallback match the PE table and guest strerror.',
    VC+'_acmdln':'32-bit ANSI command line pointer and comparison with __getmainargs.',
    VC+'_iob':'Twenty 32-byte slots. First three flags and descriptors, __iob_func and _fileno alignment.',
    VC+'_adjust_fdiv':FLAG,
    'msvcrt.dll!_adjust_fdiv':FLAG,
}


def valid_slot(row):
    key=row['dll']+'!'+row['api']
    declaration=('i386 PE data export (non-executable section)' if key.startswith(VC)
                 else 'Wine 10 + MinGW i686 data export')
    return (row['project']=='ReBF2' and key in SLOTS and row.get('declaration')==declaration
            and row.get('status') not in ('stub','conflict') and not row.get('duplicate')
            and not row.get('calls') and not row.get('convention') and row.get('words') is None
            and not row.get('argument_bits') and not row.get('returns'))


def attach(rows,report):
    pending=set(SLOTS)
    if set(report)!=pending:
        raise ValueError('unexpected CRT data inventory')
    for row in rows:
        key=row['dll']+'!'+row['api']
        if row['project']!='ReBF2' or key not in pending:
            continue
        if (not valid_slot(row) or not row['owners'] or sorted(row['owners'])!=report[key]
                or row.get('isolated') or row.get('abi_only') or row.get('candidate')):
            raise ValueError('invalid CRT data binding '+key)
        row.update(isolated='crt_data.mjs (data)',candidate='web/boot.mjs::data.'+row['api'],
                   thread='guest',browser='none',blocking=False,error='not applicable',scope=SLOTS[key])
        pending.remove(key)
    if pending:
        raise ValueError('missing CRT data imports '+str(pending))
