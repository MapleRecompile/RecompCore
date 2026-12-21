"""One isolated correctness pass over the consumer's existing guest ABI harnesses."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import shlex
import sys
from tempfile import TemporaryDirectory

SUITES='bitmap slots nomemory legacy policy internet contracts hot registration system io compat ui factory gdi network input sound beep graphics throw waveout ole nls resources intro wait tls heap environment vm unwind seh'.split()


def environment_bodies(project,env):
    """Extract the current public snapshot registrations, never a cached kit shim."""
    with TemporaryDirectory(prefix='core-env-') as tmp:
        folder=Path(tmp).resolve()
        env=dict(env,TMPDIR=str(folder),RECOMP_CORE_ROOT=str(Path(__file__).resolve().parents[1]))
        (folder/'kernel32.cpp').touch()
        (folder/'CMakeLists.txt').write_text("""cmake_minimum_required(VERSION 3.24)
project(EnvironmentContract NONE)
set(EMSCRIPTEN ON)
add_custom_target(recomp_runtime SOURCES kernel32.cpp)
add_custom_target(recomp_runtime_testing SOURCES kernel32.cpp)
include("${PROJECT_RUNTIME}/scheduler.cmake")
""")
        build=folder/'build'
        subprocess.run(['cmake','-S',folder,'-B',build,
            '-DPROJECT_RUNTIME='+str(project/'runtime'),'-DPOP_ROOT='+str(project/'tools/vendor/recomp-kit'),
            '-DPython3_EXECUTABLE='+sys.executable],env=env,check=True,stdout=subprocess.DEVNULL)
        return subprocess.check_output([sys.executable,'-B',project/'tools/s8/environment_sources.py',build],
                                       env=env,cwd=project)


def winmm_registration(project,kit):
    """Compile the consumer table and the pinned late-registration path together."""
    imports=(kit/'runtime/imports.cpp').read_text()
    misc=(kit/'runtime/misc.cpp').read_text()
    miles=(project/'backends/audio/miles.cpp').read_text()
    startup=(project/'runtime/startup.cpp').read_text()
    install='imports_register(winmm_devices, sizeof winmm_devices / sizeof winmm_devices[0]);'
    mix='unsigned count=0;\n    const auto *routes=v083_pcm_routes(count);\n    imports_register(routes,count);'
    legacy='{"WINMM.dll", "mixerOpen", 6, m_mixerNoDriver}'
    gate='#if V083_CORE_WINMM\n    '+install+'\n    '+mix+'\n#else\n    imports_register(winmm_devices, 1);\n#endif'
    if (miles.split('void s4_start_miles_output(',1)[1].count(gate)!=1 or
            'winmm_devices[] = {\n    {"winmm.dll", "mixerOpen", 5, mixer_no_driver}' not in miles or
            startup.count('s4_start_miles_output(nullptr);')!=1 or misc.count(legacy)!=1):
        raise ValueError('WinMM registration changed')
    def function(source,signature):
        start=source.index(signature)
        return source[start:source.index('\n}',start)+2]
    parts=[function(imports,s) for s in ('std::map<std::string, ImportShim> &registry()',
        'std::set<std::string> &registered_dlls()', 'std::string lower_dll(', 'std::string key_of(',
        'void imports_register(')]
    devices=[]
    for api,words in re.findall(r'\{"winmm.dll", "(\w+)", (\d+),',miles):
        if api=='mixerOpen':
            continue
        stub=f'{{"WINMM.dll", "{api}", {words}, nullptr}}'
        if misc.count(stub)!=1:
            raise ValueError('unexpected WinMM stub '+api)
        devices.append(stub)
    parts.append('const ImportShim legacy_devices[] = {'+','.join(devices)+'};')
    absent=[]
    for api in ('auxGetNumDevs','mixerGetNumDevs','mciSendCommandA','mixerClose','mixerGetLineControlsA',
                'mixerGetLineInfoA','mixerGetControlDetailsA','mixerSetControlDetails'):
        entry,=[line.strip() for line in misc.splitlines() if '{"WINMM.dll", "'+api+'",' in line]
        if startup.count('api == "'+api+'"')!=1:
            raise ValueError('missing WinMM route '+api)
        absent.append(entry)
    parts.extend(function(misc,'void m_'+api+'(') for api in ('auxGetNumDevs','mixerGetNumDevs','mciSendCommandA'))
    parts.extend([function(misc,'void m_mixerNoDriver('),'const ImportShim legacy='+legacy+';',
                  'const ImportShim absent_devices[] = {'+''.join(absent)+'};',
                  miles[miles.index('void mixer_no_driver('):miles.index('void enumerate_default_sound(')],
                  'void install(){binding::'+install+'}',
                  'void install_mix(){'+mix.replace('imports_register(', 'binding::imports_register(')+'}'])
    return '\n'.join(parts).encode()


def check_input_routes(project,core,kit,env):
    body=(core/'runtime/guest_input.inc').read_bytes()
    if body!=(project/'runtime/guest_input.inc').read_bytes():
        raise ValueError('different thread input handlers')
    with TemporaryDirectory(prefix='core-input-') as tmp:
        folder=Path(tmp)
        (folder/'CMakeLists.txt').write_text("""cmake_minimum_required(VERSION 3.24)
project(Input NONE)
add_custom_target(recomp_runtime SOURCES other.cpp user32_vcl.cpp)
include("${PROJECT_RUNTIME}/mouse-wait.cmake")
""")
        # Set up the same sources as the consumer without building other targets.
        (folder/'user32_vcl.cpp').touch()
        (folder/'other.cpp').touch()
        subprocess.run(['cmake','-S',folder,'-B',folder/'build','-DPOP_ROOT='+str(kit),
                        '-DPROJECT_RUNTIME='+str(project/'runtime')],env=env,check=True,stdout=subprocess.DEVNULL)
        generated=(folder/'build/generated/s6_user32_vcl.cpp').read_bytes()
    if generated.count(body)!=1:raise ValueError('missing generated input state')
    for name,n,handler in [('AttachThreadInput',3,'attach_thread_input'),('SetFocus',1,'queue_set_focus'),
                           ('GetFocus',0,'queue_get_focus')]:
        if generated.count(f'U("{name}", {n}, {handler})'.encode())!=1:
            raise ValueError('unexpected generated focus binding '+name)
    return generated


def wave_source(project,kit,env):
    cmake=project/'backends/audio/wave-device.cmake'
    if cmake.read_bytes()!=(Path(__file__).resolve().parents[1]/'runtime/wave-device.cmake').read_bytes():
        raise ValueError('wave device adapter differs from Core')
    mixer=cmake.with_name('wave-mixer.inc').read_bytes()
    if mixer!=(Path(__file__).resolve().parents[1]/'runtime/wave-mixer.inc').read_bytes():
        raise ValueError('PCM mixer differs from Core')
    dx=(project/'backends/directx.cmake').read_text()
    patch=dx[dx.index('if(V083_CORE_WINMM)'):dx.index('list(REMOVE_ITEM S4_DX_SOURCES "d3d8.cpp"')]
    if 'set_property(TARGET recomp_dx PROPERTY SOURCES\n    "${S4_DX_SOURCES};' not in dx:
        raise ValueError('modified DX source installation')
    with TemporaryDirectory(prefix='core-wave-') as tmp:
        work=Path(tmp)
        (work/'CMakeLists.txt').write_text("""cmake_minimum_required(VERSION 3.24)
project(WaveDevice NONE)
set(S4_DX_SOURCES waveout.cpp)
set(V083_CORE_WINMM ON)
"""+patch.replace('${CMAKE_CURRENT_LIST_DIR}',(project/'backends').as_posix())+"""
if(NOT S4_DX_SOURCES STREQUAL "${CMAKE_BINARY_DIR}/generated/s4_waveout.cpp")
  message(FATAL_ERROR "wrong waveOut source")
endif()
""")
        subprocess.run(['cmake','-S',work,'-B',work/'build','-DPOP_ROOT='+str(kit)],
                       env=env,check=True,stdout=subprocess.DEVNULL)
        generated=(work/'build/generated/s4_waveout.cpp').read_bytes()
        if __package__:
            from .winmm_routes import PCM_MIXER,AUDIO_PROBES
        else:
            from winmm_routes import PCM_MIXER,AUDIO_PROBES
        for api,(handler,_) in PCM_MIXER.items():
            entry='{"WINMM.dll","'+api+'",'+str(AUDIO_PROBES[api][0])+','+handler+'}'
            if mixer.count(entry.encode())!=1:
                raise ValueError('wrong PCM mixer binding '+api)
        if mixer not in generated:
            raise ValueError('missing PCM mixer')
        return generated


def legacy_unwind(project,core,kit,extract,env):
    header=(core/'runtime/legacy_frame.hpp').read_bytes()
    if header!=(project/'runtime/legacy_frame.hpp').read_bytes():
        raise ValueError('legacy frame adapter differs from Core')
    config=(project/'runtime/CMakeLists.txt').read_text()
    patch=config[config.index('set(S3_MSVC_SOURCE '):config.index('include("legacy-stdio.cmake")')]
    with TemporaryDirectory(prefix='core-frames-') as tmp:
        folder=Path(tmp)
        (folder/'CMakeLists.txt').write_text('cmake_minimum_required(VERSION 3.24)\nproject(Frames NONE)\n'+patch)
        subprocess.run(['cmake','-S',folder,'-B',folder/'build','-DPOP_ROOT='+str(kit.parent)],
                       env=env,check=True,stdout=subprocess.DEVNULL)
        generated=(folder/'build/generated/msvc_eh.cpp').read_text()
        if '/legacy_frame.hpp"' not in generated or generated.count('core_legacy_frame(symbol)')!=1:
            raise ValueError('missing generated frame lookup')
    return ('#define CORE_LEGACY_FRAME_TEST 1\n#include "legacy_frame.hpp"\n'
            'static bool s3_legacy_msvc_handler(uint32_t){return false;}\n'+extract(kit,generated))


def run(project,suite,verify=False,*,observer=None):
    if suite in ('heap','vm'):
        import runpy
        driver=Path(__file__).resolve().parents[1]/'tests/maple_heap.py'
        return runpy.run_path(str(driver))['contract'](project,verify,suite=='vm')
    if suite in ('wait','tls'):
        if __package__:
            from .maple_wait import run as wait_contract
        else:
            from maple_wait import run as wait_contract
        return wait_contract(project,verify,tls=suite=='tls')
    tools=project/'tools/s8'
    src=tools/(suite+'.test.cpp')
    extractor='contract_sources.py'
    flags=['--'+suite] if suite!='contracts' else []
    if suite in ('ui','factory','io','registration'):
        extractor=suite+'_sources.py'
        flags=[]
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',BINARYEN_CORES='1')
    if suite=='bitmap':
        if __package__:
            from .maple_bitmap import fixture
        else:
            from maple_bitmap import fixture
        src=Path(__file__).resolve().parents[1]/'tests/bitmap_guest.cpp'
        files=fixture(project)
    elif suite=='nomemory':
        core=Path(__file__).resolve().parents[1]
        src=core/'tests/nomemory.cpp'
        kit=project/'tools/vendor/recomp-kit'
        cmake=project/'runtime/legacy-cpp.cmake'
        startup=(project/'runtime/startup.cpp').read_text()
        gate='if (dll == "msvcp71.dll") return continue_startup && api == "?_Nomemory@std@@YAXXZ";'
        if (startup.count(gate)!=1 or (project/'runtime/CMakeLists.txt').read_text().count('include("legacy-cpp.cmake")')!=1
                or (kit/'runtime/crt_core.cpp').read_text().count('crt::register_cpp();')!=1):
            raise ValueError('unexpected VC71 allocation binding')
        with TemporaryDirectory(prefix='core-cpp-') as tmp:
            script=Path(tmp)/'build.cmake'
            script.write_text('cmake_minimum_required(VERSION 3.20)\ninclude("${binding}")\n')
            subprocess.run(['cmake','-DPOP_ROOT='+str(kit),'-Dbinding='+str(cmake),'-P',script],cwd=tmp,check=True,env=env)
            generated=(Path(tmp)/'generated/crt_cpp.cpp').read_bytes()
        entry=b'        {"msvcp71.dll", "?_Nomemory@std@@YAXXZ", ARGC_CDECL, string_error<Allocation>},\n'
        if generated.count(entry)!=1 or generated.replace(entry,b'')!=(core/'vendor/recomp-kit/runtime/crt_cpp.cpp').read_bytes():
            raise ValueError('unexpected CRT exception source')
        files={'nomemory.inc':generated,'legacy-cpp.cmake':cmake.read_bytes()}
    elif suite=='slots':
        if __package__:
            from .maple_data import fixture
        else:
            from maple_data import fixture
        src=Path(__file__).resolve().parents[1]/'tests/crt_slots.cpp'
        files=fixture(project)
    elif suite in ('internet','policy','legacy'):
        core=Path(__file__).resolve().parents[1]
        src=core/'tests'/(suite+'_guest.cpp')
        name={'policy':'guest_policy.hpp','internet':'offline_internet.hpp','legacy':'guest_crt.hpp'}[suite]
        header=(core/'runtime'/name).read_bytes()
        startup=(project/'runtime/startup.cpp').read_text()
        if header!=(project/'runtime'/name).read_bytes() or startup.count(f'#include "{name}"')!=1:
            raise ValueError('different guest adapter '+name)
        marker='guest_policy::echo.reset();\n        const ImportShim guest_policies[]' if suite=='policy' else 'offline_internet::reset();\n        const ImportShim offline_web[]'
        if suite=='legacy':marker='guest_crt::new_handler.store(0);\n        const ImportShim legacy_extensions[]'
        start=startup.index('if (continue_startup) {\n        '+marker)
        table=startup[start:startup.index('\n    }',start)+6]
        gate=startup.index('static constexpr const char *legacy_crt')
        policy=startup[gate:startup.index('\n}',startup.index('static bool allowed(',gate))+2]
        files={name:header,'guest-table.inc':table.encode(),'guest-policy.inc':policy.encode()}
    elif suite=='ole':
        core=Path(__file__).resolve().parents[1]
        src=core/'tests/ole_guest.cpp'
        header=(core/'runtime/guest_ole.hpp').read_bytes()
        if header!=(project/'runtime/guest_ole.hpp').read_bytes():
            raise ValueError('OLE handlers differ from Core')
        startup=(project/'runtime/startup.cpp').read_text()
        gate=startup.index('if (dll == "ole32.dll")')
        policy=startup[gate:startup.index(';',gate)+1]
        if (startup.count('        s6_register_ole();')!=1 or 'continue_startup &&' not in policy or
                'api.starts_with("HGlobalStream_")' not in policy or
                any('api == "'+api+'"' not in policy for api in
                    'OleInitialize OleUninitialize OleRun CoTaskMemAlloc CoTaskMemFree CoTaskMemRealloc CreateStreamOnHGlobal GetHGlobalFromStream'.split())):
            raise ValueError('unexpected OLE startup policy')
        code=next(line for line in startup.splitlines() if line.startswith('static thread_local uint32_t sta_references;'))
        code+=startup[startup.index('static void initialize_sta('):startup.index('static void is_wow64_process(')]
        code+='const ImportShim sta_entries[]={'
        for api in ('OleInitialize','OleUninitialize','CoInitialize','CoUninitialize'):
            code+=next(line.strip() for line in startup.splitlines() if '{"ole32.dll", "'+api+'",' in line)
        files={'guest_ole.hpp':header,'ole-sta.inc':(code+'};').encode(),'policy':policy.encode()}
    elif suite=='waveout':
        src=Path(__file__).resolve().parents[1]/'tests/waveout.cpp'
        kit=project/'tools/vendor/recomp-kit'
        files={Path(name).name:(kit/name).read_bytes() for name in (
            'dx/waveout.cpp','runtime/imports.h','runtime/guest.h','runtime/x86.h','dx/host_api.h')}
    elif suite in ('unwind','seh'):
        import runpy
        core=Path(__file__).resolve().parents[1]
        kit=project/'tools/vendor/recomp-kit/runtime'
        src=core/'tests'/(suite+'.cpp')
        if suite=='unwind':
            extract=runpy.run_path(str(core/'tests/unwind.py'))['bodies']
            code=extract(kit)
            if code!=extract(core/'vendor/recomp-kit/runtime'):
                raise ValueError('different VC8 unwind implementations')
            code=legacy_unwind(project,core,kit,extract,env)
        else:
            source=(kit/'seh.cpp').read_text()
            kernel=(kit/'kernel32.cpp').read_text()
            if kernel.count('"RtlUnwind", 4, k_RtlUnwind}')!=1:
                raise ValueError('unexpected RtlUnwind registration')
            code=source[source.index('constexpr uint32_t END_CHAIN'):source.index('} // namespace')]
            code+=source[source.index('void recomp_seh_validate_chain('):source.index('void recomp_seh_callback_leave(')]
            code+=source[source.index('int recomp_seh_raise('):source.index('#ifdef POPM_TESTING',source.index('void recomp_seh_unwind('))]
            start=kernel.index('void k_RtlUnwind(')
            code+=kernel[start:kernel.index('\n}',start)+2]
        files={suite+'.inc':code.encode()}
    elif suite=='environment':
        files={'environment-bodies.inc':environment_bodies(project,env)}
    elif suite=='resources':
        core=Path(__file__).resolve().parents[1]
        src=core/'tests/pe_guest.cpp'
        header=(core/'runtime/pe_resources.hpp').read_bytes()
        if header!=(project/'runtime/pe_resources.hpp').read_bytes():
            raise ValueError('PE resource wrappers differ from Core')
        startup=(project/'runtime/startup.cpp').read_text()
        start=startup.index('const ImportShim pe_resources[]')
        end='imports_register(pe_resources, std::size(pe_resources));'
        registered=startup[start:startup.index(end,start)+len(end)]
        start=startup.index('constexpr std::string_view approved[]',startup.index('static bool allowed('))
        approved=startup[start:startup.index('};',start)+2]
        words=json.loads((core/'tests/pe_image.json').read_text())
        if not words or any(type(a)!=int or type(b)!=int or not (0<=a<=4092 and 0<=b<=0xffffffff) for a,b in words):
            raise ValueError('invalid PE test image')
        image='static constexpr unsigned image_words[][2]={'+','.join('{%du,%du}'%(a,b) for a,b in words)+'};'
        files={'pe_resources.hpp':header,'pe-fixture.inc':(approved+'\n'+registered+'\n'+image).encode()}
    elif suite=='nls':
        core=Path(__file__).resolve().parents[1]
        src=core/'tests/nls_guest.cpp'
        header=(core/'runtime/nls_datetime.hpp').read_bytes()
        if header!=(project/'runtime/nls_datetime.hpp').read_bytes():
            raise ValueError('outdated calendar implementation')
        locale=(core/'runtime/nls_locale.hpp').read_bytes()
        if locale!=(project/'runtime/nls_locale.hpp').read_bytes():
            raise ValueError('outdated English locale implementation')
        startup=(project/'runtime/startup.cpp').read_text()
        start=startup.index('constexpr std::string_view approved[]',startup.index('static bool allowed('))
        approved=startup[start:startup.index('};',start)+2]
        paths=(core/'runtime/xp_path.hpp').read_bytes()
        if paths!=(project/'runtime/xp_path.hpp').read_bytes():
            raise ValueError('outdated XP path implementation')
        shell=startup.index('if (dll == "shlwapi.dll") return',start)
        approved+='\nauto shell_allowed=[](std::string_view api){'+startup[startup.index('return',shell):startup.index(';',shell)+1]+'};'
        if (startup.count('s3_register_nls();')!=1 or
                'return std::find(std::begin(approved), std::end(approved), api) != std::end(approved);' not in startup):
            raise ValueError('unexpected NLS startup policy')
        files={'xp_path.hpp':paths,'nls_datetime.hpp':header,'nls_locale.hpp':locale,'nls-approved.inc':approved.encode()}
    elif suite=='intro':
        src=Path(__file__).resolve().parents[1]/'tests/intro.cpp'
        source=(project/'runtime/resources/lazy-wz.cpp').read_bytes()
        entry=source[source.index(b'X86 *s6_intro_worker;'):source.index(b'// Let the foreground')]
        join=source[source.index(b'static void s6_join_intro_wz('):source.index(b'void s5_enable_lazy_wz(')]
        files={'intro-bodies.inc':entry+join}
    elif suite=='beep':
        src=Path(__file__).resolve().parents[1]/'tests/beep.cpp'
        host=(tools/'sound.test.cpp').read_bytes()
        files={'beep-host.inc':host[:host.index(b'constexpr unsigned K_DSBUFFER')]}
    elif suite=='throw':
        source=(project/'tools/vendor/recomp-kit/runtime/msvc_eh.cpp').read_bytes()
        files={'throw-'+name+'.inc':source[source.index(begin):source.index(end)]
               for name,begin,end in [('entry',b'void throw_exception(',b'void pass('),
                                      ('types',b'struct Exception {',b'struct State {')]}
    else:
        name='contract' if suite=='contracts' else suite
        files={name+'-bodies.inc':subprocess.check_output(
            [sys.executable,'-B',tools/extractor,*flags],cwd=project,env=env)}
    if suite in ('policy','compat','io'):
        tokens=(Path(__file__).resolve().parents[1]/'runtime/guest_tokens.hpp').read_bytes()
        startup=(project/'runtime/startup.cpp').read_text()
        if (tokens!=(project/'runtime/guest_tokens.hpp').read_bytes()
                or startup.count('#include "guest_tokens.hpp"')!=1
                or startup.count('guest_tokens.reset();')!=1
                or 'guest_process.close(arg(c, 0)) || guest_tokens.close(arg(c, 0))' not in startup
                or startup.count('{"advapi32.dll", "OpenProcessToken", 3, open_guest_process_token}')!=1
                or suite=='compat' and tokens.removeprefix(b'#pragma once') not in files['compat-bodies.inc']):
            raise ValueError('different guest token adapter')
        if suite!='compat':files['guest_tokens.hpp']=tokens
    if suite=='policy':
        cases=json.loads((core/'tests/token_cases.json').read_text())
        if len(cases)!=9 or any(len(row)!=9 or any(type(x)!=int or not 0<=x<=0xffffffff for x in row) for row in cases):
            raise ValueError('invalid shared token cases')
        table=','.join('{'+','.join(map(str,row))+'}' for row in cases)
        files['token-cases.inc']=('static constexpr unsigned token_cases[][9]={'+table+'};').encode()
    if suite=='seh':
        header=(core/'runtime/guest_filters.hpp').read_bytes()
        startup=(project/'runtime/startup.cpp').read_text()
        if (header!=(project/'runtime/guest_filters.hpp').read_bytes()
                or startup.count('#include "guest_filters.hpp"')!=1
                or startup.count('guest_filters::reset();')!=1
                or '"SetUnhandledExceptionFilter", "UnhandledExceptionFilter", "RaiseException"' not in startup
                or 'return api == "__CppXcptFilter" || api == "__dllonexit"' not in startup):
            raise ValueError('unexpected exception filter installation')
        seh3=(core/'runtime/guest_seh3.hpp').read_bytes()
        if (seh3!=(project/'runtime/guest_seh3.hpp').read_bytes()
                or startup.count('#include "guest_seh3.hpp"')!=1
                or startup.count('if (api == "_except_handler3") return true;')!=1):
            raise ValueError('unexpected SEH3 installation')
        files['guest_seh3.hpp']=seh3
        entries=[]
        for table,expected in [('kernel_filters',2),('cpp_filters',3)]:
            begin=startup.index('const ImportShim '+table+'[] = {')
            end=startup.index('imports_register('+table+', std::size('+table+'));',begin)
            rows=[line.strip() for line in startup[begin:end].splitlines() if 'guest_filters::' in line]
            if len(rows)!=expected:
                raise ValueError('unexpected exception filter registration '+table)
            entries.extend(rows)
        files['filter-entries.inc']='\n'.join(entries).encode()
    if suite=='compat':
        if __package__:
            from .registry_cases import registry_cases
        else:
            from registry_cases import registry_cases
        files['registry-cases.inc']=registry_cases(project)
        header=(Path(__file__).resolve().parents[1]/'runtime/guest_kernel.hpp').read_bytes()
        startup=(project/'runtime/startup.cpp').read_text()
        if (header!=(project/'runtime/guest_kernel.hpp').read_bytes()
                or header.removeprefix(b'#pragma once') not in files['compat-bodies.inc']
                or startup.count('#include "guest_kernel.hpp"')!=1
                or 'extended && guest_library_request(c, api.ends_with("W"))' not in startup
                or 'guest_streams = {};' not in startup):
            raise ValueError('different guest kernel adapter')
    if suite=='ui':
        core=Path(__file__).resolve().parents[1]
        files['focus-vcl.cpp']=check_input_routes(project,core,project/'tools/vendor/recomp-kit',env)
        header=(core/'runtime/guest_windows.hpp').read_bytes()
        if header!=(project/'runtime/guest_windows.hpp').read_bytes():
            raise ValueError('window handlers differ from Core')
        if (core/'runtime/guest_beep.hpp').read_bytes()!=(project/'runtime/guest_beep.hpp').read_bytes():
            raise ValueError('different MessageBeep implementation')
        miles=(project/'backends/audio/miles.cpp').read_text()
        if ('void s4_start_miles_output(const char *capture_path)\n{\n    guest_beep::submit=guest_beep::play;' not in miles
                or 'void s4_stop_miles_output()\n{\n    guest_beep::close();\n    host_audio_shutdown();' not in miles):
            raise ValueError('changed MessageBeep lifecycle')
        for name in ('user32_wide.cpp','user32_vcl.cpp'):
            if (core/'vendor/recomp-kit/runtime'/name).read_bytes()!=(project/'tools/vendor/recomp-kit/runtime'/name).read_bytes():
                raise ValueError('different User32 extension '+name)
    if suite=='network':
        sockets=(Path(__file__).resolve().parents[1]/'runtime/guest_sockets.hpp').read_bytes()
        if (sockets!=(project/'runtime/guest_sockets.hpp').read_bytes() or
                sockets.removeprefix(b'#pragma once') not in files['network-bodies.inc']):
            raise ValueError('guest socket handlers differ from Core or are absent from fixture')
        header=(Path(__file__).resolve().parents[1]/'runtime/offline_winsock.hpp').read_bytes()
        if header!=(project/'runtime/offline_winsock.hpp').read_bytes() or header.removeprefix(b'#pragma once') not in files['network-bodies.inc']:
            raise ValueError('offline Winsock handlers differ from Core or are absent from fixture')
    if suite=='waveout':
        files['winmm-bodies.inc']=winmm_registration(project,kit)
        files['wave-device.inc']=wave_source(project,kit,env)
    if suite=='io':
        core=Path(__file__).resolve().parents[1]
        process=(core/'runtime/guest_process.hpp').read_bytes()
        if process!=(project/'runtime/guest_process.hpp').read_bytes():
            raise ValueError('guest process handlers differ from Core')
        files['guest_process.hpp']=process
        section=(core/'runtime/readonly_mapping.hpp').read_bytes()
        if (section!=(project/'runtime/readonly_mapping.hpp').read_bytes()
                or section.removeprefix(b'#pragma once') not in files['io-bodies.inc']):
            raise ValueError('different read-only section ownership')
        vectors=(core/'tests/mapping_cases.json').read_bytes()
        cases=json.loads(vectors)
        if not cases or any(len(row)!=7 or any(type(n) is not int or not 0<=n<=0xffffffff for n in row)
                            for row in cases):
            raise ValueError('invalid mapping vectors')
        if src.read_text().count('#ifdef CORE_MAPPING_CASES')!=1:
            raise ValueError('mapping probe missing')
        table=',\n'.join('{'+','.join(str(n)+'u' for n in row)+'}' for row in cases)
        files['io-bodies.inc']+=('\n#define CORE_MAPPING_CASES 1\nstatic constexpr unsigned mapping_cases[][7]={'+table+'};\n').encode()
        seeks=json.loads((core/'tests/seek_cases.json').read_bytes())
        if (not seeks or src.read_text().count('#ifdef CORE_SEEK_CASES')!=1
                or any(len(row)!=8 or row[1] not in (0,1,2) or
                       any(type(n) is not int or not 0<=n<=(2**53-1 if i==7 else 0xffffffff)
                           for i,n in enumerate(row)) for row in seeks)):
            raise ValueError('invalid split offset vectors')
        table=',\n'.join('{'+','.join(str(n)+'ULL' for n in row)+'}' for row in seeks)
        files['io-bodies.inc']+=('\n#define CORE_SEEK_CASES 1\nstatic constexpr uint64_t seek_cases[][8]={'+table+'};\n').encode()
        legacy=(core/'runtime/legacy_files.hpp').read_bytes()
        if (legacy!=(project/'runtime/legacy_files.hpp').read_bytes()
                or legacy.removeprefix(b'#pragma once') not in files['io-bodies.inc']):
            raise ValueError('legacy file implementation differs or missing from fixture')
        kernel=(core/'runtime/file-kernel.inc').read_bytes()
        if kernel!=(project/'runtime/file-kernel.inc').read_bytes() or kernel not in files['io-bodies.inc']:
            raise ValueError('missing shared file primitives')
        mmio=(core/'runtime/readonly_mmio.hpp').read_bytes()
        if mmio!=(project/'runtime/readonly_mmio.hpp').read_bytes() or mmio.removeprefix(b'#pragma once') not in files['io-bodies.inc']:
            raise ValueError('MMIO handlers differ from Core or are absent from fixture')
        header=(Path(__file__).resolve().parents[1]/'runtime/readonly_files.hpp').read_bytes()
        if header!=(project/'runtime/readonly_files.hpp').read_bytes() or header.removeprefix(b'#pragma once') not in files['io-bodies.inc']:
            raise ValueError('read-only file handlers differ from Core or are absent from fixture')
    if suite=='ui':
        files['format-cases.inc']=(Path(__file__).resolve().parents[1]/'tests/ui_format.inc').read_bytes()
    if not all(code.strip() for code in files.values()):
        raise ValueError('empty guest fixture')
    hashes=dict(bodies=hashlib.sha256(b'\0'.join(files.values())).hexdigest(),
                test=hashlib.sha256(src.read_bytes()).hexdigest())
    with TemporaryDirectory(prefix='core-abi-') as tmp:
        env['TMPDIR']=tmp
        env['EMCC_CORES']='1'
        folder=Path(tmp)
        (folder/"tools/bin/s8/semantics").mkdir(parents=True)
        for name,data in files.items():
            if name.endswith('.inc'):
                (folder/name).write_bytes(data)
        options=['-std=c++20','-UNDEBUG','-iquote',folder,'-iquote',tools]
        for base in ['backends','tools/bin/s3/gen','tools/vendor/recomp-kit/runtime',
                     'tools/vendor/recomp-kit','runtime','platforms/wasm']:
            options.extend(['-I',project/base])
        if suite=='waveout':
            options.extend(['-I',kit/'dx'])
        if suite=='compat':
            source=src.read_text()
            marker='    thread_test();'
            if source.count(marker)!=1:
                raise ValueError('changed compatibility test driver')
            src=folder/'registry-compat.cpp'
            src.write_text(source.replace(marker,marker+'\n#include "registry-cases.inc"'))
        if suite=='ui':
            original=src.read_text()
            marker='    gm_put_str(buf,"%s %04x %d %%",32);'
            if original.count(marker)!=1:
                raise ValueError('changed UI format fixture')
            src=folder/'format-ui.cpp'
            src.write_text(original.replace(marker,'#include "format-cases.inc"\n'+marker))
        options.append(src)
        if suite in ('compat','io','nls','resources','ole','internet','policy','legacy','bitmap'):
            options.extend(['-I',project/'tools/bin/s8/current-guard/build/generated'])
        if suite in ('sound','beep'):
            options.extend([project/'tools/bin/s7/build/generated/s7_mixer.cpp',
                            project/'tools/vendor/recomp-kit/host/audio_math.cpp',
                            '-I',project/'tools/vendor/recomp-kit/host/audio'])
        # Hash project inputs from both preprocessing paths, including .inc
        # implementations and separately linked mixer translation units.
        dependencies={}
        core=Path(__file__).resolve().parents[1]
        wasm=['-fwasm-exceptions','-sALLOW_MEMORY_GROWTH','-sENVIRONMENT=node','-sNODERAWFS']
        if suite in ('unwind','seh'):
            wasm+=['-sSUPPORT_LONGJMP=wasm','-sSTACK_SIZE=1048576']
        if suite=='io':
            # copy_file_named has a 64 KiB local buffer. Use the consumer stack.
            stack='-sSTACK_SIZE=16777216'
            if stack not in (project/'platforms/wasm/target.cmake').read_text().split():
                raise ValueError('ReMaple guest stack changed')
            wasm.append(stack)
            hashes['stack_bytes']=16777216
            hashes['mapping_vectors']=hashlib.sha256(vectors).hexdigest()
        for compiler in (['c++'],['em++','-fwasm-exceptions']):
            rules=subprocess.check_output([*compiler,*options,'-MM','-MT','test'],
                                          cwd=folder,env=env,text=True,timeout=120)
            for rule in rules.replace(chr(92)+'\n',' ').splitlines():
                if not rule.startswith('test:'):
                    raise ValueError('unexpected dependency rule '+rule)
                for name in shlex.split(rule[5:]):
                    path=(folder/name).resolve(strict=True)
                    for prefix,root in [('maple',project),('core',core)]:
                        if path.is_relative_to(root):
                            key=prefix+'/'+path.relative_to(root).as_posix()
                            dependencies[key]=hashlib.sha256(path.read_bytes()).hexdigest()
                            break
        if not dependencies:
            raise ValueError('empty project dependencies '+suite)
        hashes['inputs']=hashlib.sha256(json.dumps(dependencies,sort_keys=True).encode()).hexdigest()
        if verify:
            return hashes
        if observer:
            probe=folder/'observed.cpp'
            probe.write_text(observer.instrument(suite,src.read_text()))
            options[options.index(src)]=probe
        def check(*cmd):
            capture=observer and cmd[0] in ('./native','node')
            proc=subprocess.run(cmd,cwd=folder,env=env,check=True,timeout=120,
                                stdout=subprocess.PIPE if capture else sys.stderr)
            if capture:
                observer.record(suite,cmd[0],proc.stdout)
        check('c++',*options,'-o','native')
        check('./native')
        check('em++',*options,*wasm,'-o','guest.js')
        check('node','guest.js')
    print(suite,'native + wasm OK',file=sys.stderr,flush=True)
    if hashes!=run(project,suite,verify=True):
        raise ValueError('fixture changed during test '+suite)
    return hashes


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('--suite',choices=SUITES,action='append')
    parser.add_argument('--report',type=Path)
    parser.add_argument('--verify',type=Path)
    args=parser.parse_args()
    if args.verify:
        expected=json.loads(args.verify.read_text())
        for name,evidence in expected.items():
            if name not in SUITES or run(args.project.resolve(),name,True)!=evidence:
                raise ValueError('stale evidence '+name)
        sys.exit(0)
    data={name:run(args.project.resolve(),name) for name in args.suite or SUITES}
    if args.report:
        args.report.write_text(json.dumps(data,sort_keys=True,indent=2)+'\n')
