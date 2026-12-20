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


def object_methods():
    specs={
        '??1BaseEffectParams@NovintHFX@@UAE@XZ':(0,3,'Release owned name and replace derived vptr. No base virtual calls.'),
        '?SetVar@BaseEffectParams@NovintHFX@@UAE_NPBD0@Z':(2,10,'Scalar text conversion, unknown names and first double before a comma on built-in classes.'),
        '?RunSetCommand@BaseEffectParams@NovintHFX@@UAE_NPAD@Z':(1,8,'Mutable scalar and indexed commands, delimiters and malformed input.'),
    }
    for cls in CLASSES:
        suffix=cls+'EffectParams@NovintHFX@@'
        specs['??0'+suffix+'QAE@XZ']=(0,4,'Pinned initial stores including padding, guest slots 0-43 and scalar/array deletion.')
        specs['?StandardEffectName@'+suffix+'UBEPBDXZ']=(0,3,'Shared Anchor fallback and object-owned name override.')
        specs['?GetStaticInfoClass@'+suffix+'UAEPAUParamsStaticClass@2@XZ']=(0,2,'Stable descriptor, field vector, names, type and count. No descriptor virtual calls.')
    return specs


def object_evidence(project,locked):
    report=json.loads(subprocess.check_output(['node','tests/haptic_objects.mjs'],cwd=project))
    layouts=json.dumps(report.pop('objects'),sort_keys=True).encode()
    actual=subprocess.check_output([sys.executable,'-B','tests/haptic_layout.py'],cwd=project,input=layouts)
    if actual.decode().strip()!=locked:
        raise ValueError('wrong Novint object runtime')
    from hashlib import sha256
    report['layouts']=sha256(layouts).hexdigest()
    return report


def attach_objects(rows,report,wasm):
    specs=object_methods()
    if (report['wasm']!=wasm or report['methods'].keys()!=specs.keys()
            or not all(re.fullmatch('[0-9a-f]{64}',report[k]) for k in ('layouts','trace'))):
        raise ValueError('invalid haptic object report')
    for row in rows:
        api=row['api']
        if row['project']!='ReBF2' or row['dll']!='novinthfx.dll' or api not in report['methods']:
            continue
        n,count,scope=specs.pop(api)
        if (row.get('convention')!='thiscall' or row.get('words')!=n or row.get('argument_bits')!=[32]*n
                or not row['owners'] or row.get('duplicate') or row.get('status') in ('conflict','stub')
                or row.get('isolated') or row.get('abi_only') or not row.get('declaration','').startswith('llvm-undname')
                or report['methods'][api]!={'words':n,'count':count}):
            raise ValueError('invalid haptic object binding '+api)
        row.update(candidate='web/boot.mjs',thread='guest',blocking=False,browser='input',
                   error='zero on mismatch' if n else 'invalid guest range',
                   isolated=f'haptic_objects.mjs ({count})',scope=scope,
                   declaration=row['declaration']+' ECX, linked cleanup')
    if specs:
        raise ValueError('missing haptic object bindings')


def device_evidence(project,locked):
    report=json.loads(subprocess.check_output(['node','tests/haptic_devices.mjs'],cwd=project))
    actual=subprocess.check_output([sys.executable,'-B','tests/haptic_device_abi.py'],cwd=project,
                                   input=json.dumps(report['methods']).encode())
    if actual.decode().strip()!=locked:
        raise ValueError('wrong haptic device runtime')
    return report


DEVICE_CASES={
    'AttachApplication@HapticsSystem':(1,2,'Copy application data and test absent and simulated input.'),
    'ConnectedDeviceCount@HapticsSystem':(0,4,'Cached count before and after enumeration.'),
    'RecountConnectedDevices@HapticsSystem':(0,2,'Enumerate two simulated devices and disconnection.'),
    'RunDevice@HapticsSystem':(2,5,'No device, invalid and duplicate selection, two independent devices.'),
    'StopRunningDevice@HapticsSystem':(1,4,'Null, removal, compact device list and free storage.'),
    'StartMouse@HapticsSystem':(1,1,'Select a guest mouse source. No OS cursor movement.'),
    'InputUpdate@HapticsSystem':(0,4,'Zero, one and two sampled devices.'),
    'GetButtonData@Device':(3,5,'Current, pressed, released and optional guest outputs.'),
    'GetEffectStack@Device':(0,2,'Per-device guest stack pointer.'),
    'InputUpdate@Device':(0,2,'Button transitions and repeated samples.'),
    'GetToolPosition@Device':(1,2,'Three doubles per device and signed zero.'),
    'CreateNewEffect@Stack':(4,2,'Simulated factory lookup, output and missing name.'),
    'CreateStandardEffect@Stack':(3,2,'Direct and virtual stack creation with manual flag and missing name.'),
    'CreateStandardEffect@Device':(3,2,'Device stack forwarding and missing name.'),
}


def valid_device_slot(row):
    return (row['project']=='ReBF2' and row['dll']=='novinthfx.dll' and row['api']=='Haptics'
            and sorted(row.get('owners',[]))==['BF2.exe'] and row.get('status') not in ('stub','conflict')
            and not row.get('duplicate') and not row.get('calls') and not row.get('convention')
            and row.get('words') is None and not row.get('argument_bits') and not row.get('returns')
            and row.get('declaration')=='i386 PE data export (non-executable section)')


def attach_devices(rows,report,wasm):
    if (report['wasm']!=wasm or not re.fullmatch('[0-9a-f]{64}',report['trace'])
            or len(report['methods'])!=len(DEVICE_CASES) or report['sites']!=['BF2.exe']):
        raise ValueError('invalid device report')
    pending=set(DEVICE_CASES)
    data=False
    for row in rows:
        if row['project']!='ReBF2' or row['dll']!='novinthfx.dll':
            continue
        api=row['api']
        if api=='Haptics':
            if data or row.get('candidate') or not valid_device_slot(row):
                raise ValueError('unexpected Haptics data slot')
            data=True
            row.update(candidate='web/boot.mjs::hapticData',isolated='haptic_devices.mjs (data)',
                       scope='Guest IAT points to process device vector. No driver.',thread='guest',
                       blocking=False,browser='input',error='not applicable')
            continue
        if api not in report['methods']:
            continue
        key='@'.join(api[1:].split('@')[:2])
        if key=='CreateStandardEffect@BaseEffectParams':
            key='CreateStandardEffect@'+api.split('PAV',1)[1].split('@')[0]
        if key not in pending:
            raise ValueError('unexpected haptic API '+api)
        pending.remove(key)
        n,count,scope=DEVICE_CASES[key]
        prior='optional_dispatch.mjs (1)' if key.startswith('AttachApplication@') else None
        if (row.get('convention')!='thiscall' or row.get('words')!=n or row.get('argument_bits')!=[32]*n
                or not row['owners'] or row.get('duplicate') or row.get('status') in ('conflict','stub')
                or row.get('isolated') or row.get('abi_only')!=prior
                or report['methods'][api]!={'words':n,'count':count}):
            raise ValueError('invalid haptic device binding '+api)
        row.pop('abi_only',None)
        row.update(candidate='web/boot.mjs',thread='guest',blocking=False,browser='input',
                   error='false on failure' if row.get('returns')=='bool' else 'invalid guest range',
                   isolated=f'haptic_devices.mjs ({count})',scope=scope,
                   declaration=row['declaration']+' ECX, pinned cleanup')
    if pending or not data:
        raise ValueError('missing haptic device bindings')
