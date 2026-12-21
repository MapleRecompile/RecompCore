"""Verify legacy CRT data imports through the real guest data registry."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

SLOTS={
    ('msvcr71.dll','_iob'):'Twenty 32-byte records, three standard stream identities, flags and descriptors. Shared __iob_func and arena reset.',
    ('msvcr71.dll','_adjust_fdiv'):'Separate zero-initialized writable VC71 flag and reset.',
    ('msvcrt.dll','_adjust_fdiv'):'Shared across case-insensitive DLL imports, independent of VC71 and reset.',
}
LABEL='crt_slots.cpp (data)'


def fixture(project):
    kit=project/'tools/vendor/recomp-kit'
    runtime=project/'runtime'
    startup=(runtime/'startup.cpp').read_text()
    cmake=(runtime/'CMakeLists.txt').read_text()
    script=runtime/'legacy-stdio.cmake'
    if cmake.count('include("legacy-stdio.cmake")')!=1 or cmake.index('include("legacy-stdio.cmake")')>cmake.index('set_property(TARGET recomp_runtime PROPERTY SOURCES'):
        raise ValueError('missing generated CRT binding')
    with TemporaryDirectory(prefix='core-stdio-') as tmp:
        subprocess.run(['cmake','-DPOP_ROOT='+str(kit),'-P',script],cwd=tmp,check=True)
        stdio=(Path(tmp)/'generated/crt_stdio.cpp').read_text()
    imports=(kit/'runtime/imports.cpp').read_text()
    loader=(kit/'runtime/loader.cpp').read_text()
    def section(text,a,b):
        begin=text.index(a)
        return text[begin:text.index(b,begin)]
    def body(text,sig):
        return section(text,sig,'\n}')+'\n}\n'
    gate=section(startup,'    if (continue_startup) {\n        imports_register_data("msvcr71.dll"', '    if (!loader_load(argv[1]))')
    data=section(imports,'struct DataImport {','// Baton-free shims')
    data+=body(imports,'std::string lower_dll(')+body(imports,'std::string key_of(')
    data+=section(imports,'void imports_register_data(', 'uint32_t imports_data_count(')
    data+='namespace crt {\n'+section(stdio,'struct File {','uint32_t stream_address(')
    data+=body(stdio,'void iob_(')
    data+='void install(){\n'+section(stdio,'    imports_register_data_init("msvcr80.dll", "_iob"', '\n}')+'\n}\n}\n'
    data+='void startup(bool continue_startup){\n'+gate+'}\n'
    data+='bool bind_slot(std::string dll,const char *namebuf,U slot){\nfor(;;){\n'
    data+=section(loader,'            uint32_t data = imports_alloc_data(', '            uint32_t tramp = imports_alloc_trampoline(').replace('continue;', 'return true;')
    data+='return false;}}\n'
    return {'slot-bodies.inc':data.encode(),'stdio-overlay':script.read_bytes()}


def valid(row):
    return (row['project']=='ReMaple' and (row['dll'],row['api']) in SLOTS and row.get('owners')
            and row.get('declaration')=='Wine 10 + MinGW i686 data export'
            and row.get('status') not in ('stub','conflict') and row.get('words') is None
            and not any(row.get(k) for k in ('calls','convention','argument_bits','returns','duplicate',
                                             'project_bindings','abi_only','candidate','guest_export')))


def attach(rows,evidence):
    if not evidence.get('slots'):raise ValueError('missing data import evidence')
    pending=set(SLOTS)
    for row in rows:
        key=row['dll'],row['api']
        if row['project']!='ReMaple' or key not in SLOTS:continue
        if key not in pending or row.get('isolated') or not valid(row):
            raise ValueError('invalid CRT data binding '+str(key))
        pending.remove(key)
        source='generated/crt_stdio.cpp::iob_init' if key[1]=='_iob' else 'runtime/startup.cpp::imports_register_data'
        row.update(isolated=LABEL,scope=SLOTS[key],crt_location=source,error='not applicable',
                   thread='guest',browser='none',blocking=False)
    if pending:raise ValueError('missing CRT data imports '+str(pending))
