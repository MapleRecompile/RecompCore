"""Pair the linked i386 parameter methods with the locked DLL's normal returns."""
import json
import re
import subprocess
import sys

VECTORS={
    '??4Vect3@NovintHFX@@QAEAAU01@ABU01@@Z':'Three double assignments and self-assignment.',
    '??AVect3@NovintHFX@@QAEAANH@Z':'References returned for indices 0 to 2.',
    '??DVect3@NovintHFX@@QBE?AU01@ABN@Z':'Hidden result, signed zero and sequential aliased scalar reads.',
    '?Normalize@Vect3@NovintHFX@@QBE?AU12@XZ':'Hidden result, unit direction and zero-vector NaNs. No x87 precision parity.',
}
CLASSES=('Constant','ControlBox','Envelope')


def inventory():
    methods=set(VECTORS)
    for cls in CLASSES:
        owner=cls+'EffectParams@NovintHFX@@'
        methods.add('?GetVarType@'+owner+'UBEDPBDPAH@Z')
        for verb,sigs in [('GetVar',['AAH','AAM','AAN','AA_N','PAX']),('SetVar',['H','M','N','_N','PAX'])]:
            for sig in sigs:
                for index in ('','H'):
                    methods.add('?'+verb+'@'+owner+'UAE_NPBD'+index+sig+'@Z')
    return methods


def evidence(project,locked):
    report=json.loads(subprocess.check_output(['node','tests/haptic_dispatch.mjs'],cwd=project))
    if report['words'].keys()!=inventory():
        raise ValueError('changed haptic method set')
    abi=json.loads(subprocess.check_output([sys.executable,'-B','tests/haptic_abi.py'],cwd=project,
                                          input=json.dumps(report['words']).encode()))
    if abi['runtime']!=locked:
        raise ValueError('changed Novint runtime')
    return dict(report,**abi)


def rejected_methods():
    rejected=set()
    for api in inventory():
        if not api.startswith(('?GetVar@','?SetVar@')):
            continue
        verb,owner=api.split('@')[:2]
        sig=api.split('PBD')[1][:-2]
        allowed={'AAH','AAN','AA_N'} if verb=='?GetVar' else {'H','N','_N'}
        if owner!='ConstantEffectParams':
            allowed.add('HAAN' if verb=='?GetVar' else 'HN')
        if owner=='ControlBoxEffectParams' and verb=='?SetVar':
            allowed.add('H_N')
        if sig not in allowed:
            rejected.add(api)
    return rejected


def attach(rows,report,wasm):
    expected=inventory()
    reject=set(report['reject'])
    if (report['wasm']!=wasm or not re.fullmatch('[0-9a-f]{64}',report['trace'])
            or report['words'].keys()!=expected or report['counts'].keys()!=expected
            or report['reject']!=sorted(rejected_methods())):
        raise ValueError('invalid haptic dispatch report')
    for row in rows:
        api=row['api']
        if row['project']!='ReBF2' or row['dll']!='novinthfx.dll' or api not in expected:
            continue
        expected.remove(api)
        count=report['counts'][api]
        n=report['words'][api]
        if (type(count) is not int or count<2 or type(n) is not int or n!=row.get('words')
                or row.get('convention')!='thiscall' or not row['owners'] or row.get('duplicate')
                or row.get('status') in ('conflict','stub') or row.get('isolated') or row.get('abi_only')
                or sum(row['argument_bits'])!=32*n or not row.get('declaration','').startswith('llvm-undname')):
            raise ValueError('invalid haptic binding '+api)
        if api in reject:
            if count!=(5 if api=='?GetVar@ControlBoxEffectParams@NovintHFX@@UAE_NPBDHAA_N@Z' else 2):
                raise ValueError('invalid unconditional rejection '+api)
            scope='Pinned XOR AL,AL and RET only. False for known and unknown names without touching output or object.'
        elif api in VECTORS:
            scope=VECTORS[api]
        elif count<=2:
            raise ValueError('missing accepted parameter '+api)
        elif api.startswith('?GetVarType'):
            scope='Type code, optional element count and unknown names.'
        elif api.startswith('?SetVar'):
            scope='Named field stores and mismatches. Array endpoints and upper bound where applicable.'
        elif api.endswith('HAAN@Z'):
            scope='Indexed double output, endpoints and upper bound.'
        elif api.endswith('AAH@Z'):
            scope='Scalar integer name probe leaves output untouched.'
        else:
            scope='Inherited scalar consumes reference into object. Class-specific boolean names leave output untouched.'
        row.update(candidate='web/boot.mjs',thread='guest',blocking=False,browser='input',
                   error='invalid guest range' if api in VECTORS else 'zero on mismatch',
                   isolated=f'haptic_dispatch.mjs ({count})',scope=scope,
                   declaration=row['declaration']+' ECX, pinned cleanup')
    if expected:
        raise ValueError('missing haptic bindings')
