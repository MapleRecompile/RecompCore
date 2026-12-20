"""Cross-check real guest CRT object calls against the VC71 import inventory."""
from collections import namedtuple
import re

Entry=namedtuple('Entry','cc words result scope')
HANDLER='?_set_new_handler@@YAP6AHI@ZP6AHI@Z@Z'
ENTRIES={
    '??0exception@@QAE@XZ':Entry('thiscall',0,'this','Empty message, default what and object extent.'),
    '??0exception@@QAE@ABQBD@Z':Entry('thiscall',1,'this','Indirect message pointer, owned copy and deletion.'),
    '??0exception@@QAE@ABV0@@Z':Entry('thiscall',1,'this','Deep copy of owned message, shallow copy of borrowed string.'),
    '??0bad_cast@@QAE@PBD@Z':Entry('thiscall',1,'this','Direct message, distinct guest vtable, scalar and vector deletion.'),
    '??0bad_cast@@QAE@ABV0@@Z':Entry('thiscall',1,'this','Independent message copy and derived vtable.'),
    '??1exception@@UAE@XZ':Entry('thiscall',0,'void','Retain borrowed storage and release owned message.'),
    '??1bad_cast@@UAE@XZ':Entry('thiscall',0,'void','Release message and restore base vtable.'),
    '??1type_info@@UAE@XZ':Entry('thiscall',0,'void','Release cached name, preserve inline type bytes. No RTTI lookup.'),
    '?what@exception@@UBEPBDXZ':Entry('thiscall',0,'char const *','Direct and virtual lookup, fallback and explicit messages.'),
    HANDLER:Entry('cdecl',1,'int (__cdecl *)(unsigned int)','Swap and remove the guest allocation failure callback.'),
    '_callnewh':Entry('cdecl',1,'int','No handler, signed and unsigned callback results. Simulated guest return.'),
}


def attach(rows,sample,wasm):
    methods=sample['methods']
    if (sample['wasm']!=wasm or set(methods)!=set(ENTRIES)
            or not re.fullmatch('[0-9a-f]{64}',sample['trace'])):
        raise ValueError('incomplete CRT object evidence')
    pending=set(methods)
    for row in rows:
        api=row['api']
        if row['project']!='ReBF2' or row['dll']!='msvcr71.dll' or api not in pending:
            continue
        spec=ENTRIES[api]
        record=methods[api]
        count=record['count']
        if (row.get('candidate')!='web/boot.mjs' or row.get('calls') or not row.get('owners')
                or row.get('isolated') or row.get('abi_only') or row.get('duplicate')
                or row.get('status') in ('conflict','stub') or not row.get('declaration')
                or (row.get('convention'),row.get('words'))!=(spec.cc,spec.words)
                or row.get('argument_bits')!=[32]*spec.words
                or (record['cc'],record['words'])!=(spec.cc,spec.words)
                or type(count) is not int or count<1
                or row.get('returns')!=spec.result and not (api=='_callnewh' and not row.get('returns'))):
            raise ValueError('invalid VC71 object binding '+api)
        row.update(returns=spec.result,isolated=f'crt_objects.mjs ({count})',scope=spec.scope,
                   error='zero if absent or declined' if api=='_callnewh' else 'none',
                   thread='guest',browser='none',blocking=None if api=='_callnewh' else False)
        pending.remove(api)
    if pending:
        raise ValueError('missing CRT object rows '+str(pending))
