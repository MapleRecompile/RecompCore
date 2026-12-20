"""Replay linked PE exports independently of game startup and gameplay counts."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

BASELINE=Path(__file__).resolve().parents[1]/'docs/baselines/bf-guest-calls.json'
SUITES={'d3dx':('d3dx9_25.dll',49,100),'msvcp':('msvcp71.dll',174,382),
        'memory':('memory.dll',14,36),'pcregexp':('pcregexp.dll',7,38),
        'python':('dice_py.dll',38,147)}
# VC7 virtual base constructors take a trailing most-derived flag absent from the name.
STREAM='??0?$basic_{}stringstream@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@QAE@'
INITIAL='ABV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@1@H@Z'
HIDDEN={STREAM.format(k)+'H@Z':1 for k in ('o','')}
HIDDEN[(STREAM.format('')+INITIAL).replace('@D@','@G@').replace('DU?','GU?')]=2
HIDDEN.update({STREAM.format(k)+INITIAL:2 for k in ('i','')})


def collect(project):
    files=['tests/guest_exports.mjs','tests/guest_dispatch.mjs','web/strings.mjs']
    reports={}
    for suite in SUITES:
        script=f'tests/{suite}_exports.mjs'
        files.append(script)
        small,large=[json.loads(subprocess.check_output(['node',script,str(step)],cwd=project))
                     for step in (1,4096)]
        if small!=large:
            raise ValueError('divergent guest calls '+suite)
        reports[suite]=small
    reports['sources']={f:hashlib.sha256((project/f).read_bytes()).hexdigest() for f in files}
    return reports


PY_VARARGS={'PyErr_Format':2,'PyObject_CallFunction':2,'PyObject_CallMethod':3}
PY_DATA={'Py_NoSiteFlag':'int','Py_VerboseFlag':'int','PyExc_RuntimeError':'PyObject *',
         '_Py_NoneStruct':'PyObject',**{'Py'+t+'_Type':'PyTypeObject' for t in ('Int','String','Float','Tuple','CObject')}}


def valid_python_object(row):
    name=row['api']
    return (row['project']=='ReBF2' and row['dll']=='dice_py.dll' and name in PY_DATA
            and not row.get('calls') and not row.get('convention') and row.get('words') is None
            and not row.get('argument_bits') and not row.get('returns')
            and row.get('guest_export')=='guest export dice_py.dll!'+name
            and row.get('declaration')=='i386 PE data export (non-executable section) CPython 2.3.4 '+PY_DATA[name])


def attach_objects(index,objects,tables,kinds):
    dll='dice_py.dll'
    if set(objects)!=set(kinds['data']) or set(objects)!=set(PY_DATA):
        raise ValueError('incomplete Python object coverage')
    if len({e['rva'] for e in objects.values()})!=len(objects):
        raise ValueError('aliased Python objects')
    for name,e in objects.items():
        row=index.get((dll,name))
        if (not row or not valid_python_object(row) or row.get('abi_only') or row.get('isolated') or row.get('candidate')
                or row.get('status') in ('stub','conflict') or name in kinds['forwarded']
                or tables[dll].get(name)!=e['rva'] or not e['owners'] or sorted(row['owners'])!=e['owners']):
            raise ValueError('invalid Python object '+name)
        detail={'Py_NoSiteFlag':'Set before initialization and verify retained value.',
                'Py_VerboseFlag':'Write, read and restore before initialization.',
                'PyExc_RuntimeError':'Compare exception indicator and sys.last_type with exported pointer.',
                '_Py_NoneStruct':'Compare list element identity and NoneType name.'}
        row.update(isolated='python_exports.mjs (data)',thread='guest',browser='none',blocking=False,
                   error='not applicable',scope=detail.get(name,'Check type name and instance type pointer.'))


def python_scope(api):
    detail={
        'PyInt_AsLong':'Signed limits, valid -1 and invalid None distinguished by exception state.',
        'PyString_AsString':'Read string buffer and reject integer.',
        'PyCObject_AsVoidPtr':'Recover original pointer and reject integer.',
        'PyErr_Format':'RuntimeError formatted with one decimal argument and fetched.',
        'PyErr_Print':'Clear error and verify sys.last_type and sys.last_value. No console capture.',
        'PyErr_Occurred':'Indicator after failing indexes and missing attribute, and after clear.',
        'PyErr_Clear':'Clear exception state and resume calls.',
        'PyErr_SetString':'Set RuntimeError and check exception identity.',
        'PyFloat_AsDouble':'x87 return including negative zero and failed None conversion.',
        'PyFloat_FromDouble':'Two stack words and object type, round trip through x87.',
        'PyRun_SimpleString':'In-memory list and function definitions, verify through __main__.',
        'PyObject_CallFunction':'Integer or string vararg, including failed callback lookup.',
        'PyObject_CallMethod':'String find and missing method.',
        'PyObject_CallObject':'Tuple arguments, classic class construction bound method and missing argument.',
        'PyObject_GetAttrString':'Module and method attributes, absent name sets exception.',
        'PyObject_SetAttrString':'Set, read back and delete module attribute.',
        'Py_InitModule4':'API version 1012, module doc and METH_O callback.',
        'PyCFunction_NewEx':'METH_O calling linked attribute getter with module as self.',
        'PyClass_New':'Classic class with empty dictionary and no bases.',
        'PyMethod_New':'Method metadata and invocation with bound instance.',
        'PyCallable_Check':'Integer, Python function, bound method and C callable.',
        'PyType_IsSubtype':'Identical and distinct built-in types.',
        'PyImport_ImportModule':'Existing in-memory modules only.',
        'PyModule_GetDict':'Read back list in __main__ after script execution.',
    }
    for prefix,scope in [('PyInt_','Signed 32-bit limits and -1 without exception.'),
                         ('PyString_','Copied NUL-terminated ASCII and buffer access.'),
                         ('PyTuple_','Tuple construction, inserted references, borrowed reads and index error.'),
                         ('PyList_','List from script, borrowed items, None and index error.'),
                         ('PyDict_','Classic class dictionary or module name lookup, missing name without exception.'),
                         ('PyCObject_','Opaque guest pointer round trip without destructor.'),
                         ('Py_','Embedded interpreter startup without site and shutdown state.')]:
        if api.startswith(prefix):
            detail.setdefault(api,scope)
    return detail[api]


MEMORY_ABI={'addMemoryName','get_total_bytes_allocated','get_total_allocation_call_count',
            'get_accumulated_bytes_allocated','get_accumulated_allocation_call_count',
            'register_err_callback','memory_update_modules','nextPhysicFrame','nextVisualFrame'}
D3DX_FAILURE={'D3DX'+name for name in (
    'ComputeNormals ConvertMeshSubsetToSingleStrip CreateBox CreateCylinder CreateFontA '
    'CreateLine CreateMesh CreateMeshFVF CreatePolygon CreateRenderToSurface CreateSphere CreateTexture '
    'CreateTextureFromFileExA CreateTextureFromFileInMemory CreateTorus DisassembleEffect FillTexture '
    'FilterTexture GetImageInfoFromFileA LoadSurfaceFromMemory SaveSurfaceToFileA '
    'SaveTextureToFileA').split()}


def scope(api,suite):
    if suite=='pcregexp':
        return 'Both VC7 pattern constructors, two offsets, captures and markers, no match, reset and reuse.', 'zero on no match' if api.startswith('?match@') else 'invalid pattern untested'
    if suite=='memory':
        if api.startswith('?getStatus@'):
            return 'Check Final build version and date in returned string.', 'invalid input untested'
        if api[1:].split('@')[0] in MEMORY_ABI:
            return 'Final build returns zero or immediately returns. No accounting or callback behavior.', 'none'
        if 'max_alloc_size' in api:
            return 'Read back changed and default allocation limits.', 'none'
        return 'Allocate distinct blocks, check sizes and contents, release in reverse order.', 'allocation failure untested'
    if suite=='d3dx':
        if api in D3DX_FAILURE:
            if api=='D3DXCreateTextureFromFileExA':
                return 'Missing virtual file, output untouched. Failure only.', 'D3DXERR_INVALIDDATA'
            return 'Null input, output slots checked. Failure only, no rendering.', 'D3DERR_INVALIDCALL'
        if api=='D3DXAssembleShader':
            return 'VS 1.1 tokens and syntax error buffer, COM release.', 'D3DXERR_INVALIDDATA'
        if api=='D3DXCreateEffectCompiler':
            return 'Effect descriptor and compiler error buffer, COM release.', 'E_FAIL'
        if api=='D3DXGetImageInfoFromFileInMemory':
            return 'Uncompressed RGB BMP and ARGB DDS metadata only.', 'HRESULT'
        if api.startswith('D3DXCreate'):
            return 'COM object creation and vtable calls without a device.', 'HRESULT'
        if api=='D3DXGetShaderConstantTable':
            return 'Synthetic shader tokens with and without CTAB.', 'HRESULT'
        if api=='D3DXGetShaderVersion':
            return 'Synthetic shader version tokens.', 'invalid input untested'
        if api=='D3DXMatrixInverse':
            return 'Invertible and singular matrices.', 'NULL for singular matrix'
        if api.startswith('D3DXCompute'):
            return 'Three vertices with 16-byte stride.', 'HRESULT'
        return 'Fixed numeric fixtures in guest memory, no rendering.', 'invalid input untested'
    if api.startswith(('?_Getcat@','?_Incref@','?is@')):
        return 'VC7 ctype creation and reuse, reference count or wide character masks.', 'invalid input untested'
    if api.startswith(('?getloc@','??1locale@','?_Getfacet@')):
        return 'Default stream locale, absent facet slot and locale destruction.', 'custom locale untested'
    if api.startswith(('?clear@','?widen@')):
        return 'Narrow and wide streams, state readback or ASCII widening.', 'exception path untested'
    if 'P6AAAV01@AAV01@@Z' in api:
        return 'Guest manipulator callback for whitespace or newline on string stream.', 'exception path untested'
    if '_Lockit' in api:
        return 'Uncontended constructor and destructor only.', 'contention untested'
    if 'complex' in api:
        return 'Fixed complex operands.', 'exception path untested'
    if 'basic_string@' in api and 'stream' not in api:
        return 'In-memory VC7 strings, valid storage only.', 'exception path untested'
    return 'Isolated VC7 calls with no external file IO.', 'exception path untested'


def attach(rows,report,tables,fixture):
    index={(r['dll'],r['api']):r for r in rows if r['project']=='ReBF2'}
    for suite,(dll,count,total) in SUITES.items():
        result=report[suite]
        entries=result['entries']
        if (result['dll']!=dll or result['wasm']!=fixture['wasm'] or len(entries)!=count
                or not re.fullmatch('[a-f0-9]{64}',result['trace']) or result['calls']!=total
                or sum(e['calls'] for e in entries.values())>total):
            raise ValueError('invalid guest report '+suite)
        kinds=fixture['import_kinds'][dll]
        for api,e in entries.items():
            row=index.get((dll,api))
            if (not row or row.get('guest_export')!='guest export '+dll+'!'+api
                    or row.get('status') in ('stub','conflict') or row.get('calls')
                    or row.get('candidate') or row.get('isolated') or row.get('abi_only')
                    or api in kinds['data'] or api in kinds['forwarded']
                    or tables[dll].get(api)!=e['rva'] or not e['owners']
                    or sorted(row['owners'])!=e['owners'] or row['convention']!=e['cc']
                    or type(e['calls']) is not int or e['calls']<=0 or type(e['words']) is not int):
                raise ValueError('invalid guest export '+api)
            if suite=='msvcp' and api in HIDDEN:
                n=HIDDEN[api]
                if (row['convention']!='thiscall' or row['returns']!='this' or row['words']!=n
                        or row['argument_bits']!=[32]*n or e['words']!=n+1):
                    raise ValueError('unexpected stream constructor '+api)
                row.update(words=n+1,argument_bits=[32]*(n+1),
                           declaration=f'llvm-undname i686 thiscall/{n} + observed virtual base flag ({n+1} slots)')
            if suite=='python' and api in PY_VARARGS:
                fixed=PY_VARARGS[api]
                if (row['words'] is not None or row['argument_bits']!=[32]*fixed
                        or row['declaration']!=f'CPython 2.3.4 i686 cdecl/{fixed}+...' or e['words']!=fixed+1):
                    raise ValueError('invalid Python varargs '+api)
            elif row['words']!=e['words']:
                raise ValueError('invalid guest stack '+api)
            if suite=='python':
                errors={'PyInt_AsLong':'-1 with exception','PyFloat_AsDouble':'-1.0 with exception',
                       'PyErr_Occurred':'NULL if clear','PyErr_Format':'NULL with exception',
                       'PyDict_GetItemString':'NULL if absent','PyRun_SimpleString':'nonzero',
                       'PyType_IsSubtype':'predicate','PyCallable_Check':'predicate','Py_IsInitialized':'predicate'}
                fallback='none' if row['returns']=='void' else 'NULL' if '*' in row['returns'] else '-1'
                detail=python_scope(api)
                error=errors.get(api,fallback)
            else:
                detail,error=scope(api,suite)
            abi_only=suite=='memory' and api[1:].split('@')[0] in MEMORY_ABI
            row['abi_only' if abi_only else 'isolated']=f"{suite}_exports.mjs ({e['calls']})"
            row.update(scope=detail,
                       thread='guest',browser='none',blocking=api.startswith('??0_Lockit'),error=error)
        if suite=='python':
            if sum(e['calls'] for e in entries.values())!=total-2:  # PyErr_Fetch and PyObject_Str
                raise ValueError('invalid Python import count')
            attach_objects(index,result['objects'],tables,kinds)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    result=collect(args.project)
    if args.write:
        BASELINE.write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
    elif result!=json.loads(BASELINE.read_text()):
        raise SystemExit('changed guest exports')
