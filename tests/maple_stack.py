"""Instrument only the counted import paths in a private Wasm link."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))


def once(source,marker,replacement):
    if source.count(marker)!=1:
        raise ValueError('changed import path: '+marker)
    return source.replace(marker,replacement)


def instrument(kit,policy):
    point='static bool imports_command_stream(X86 *c, uint32_t target) {'
    kit=once(kit,point,Path(__file__).with_suffix('.inc').read_text()+'\n'+point)
    # Deferred, leaf, regular, and specialized field dispatch all count calls.
    for marker,leave in [
            ('if (imports_cs_defer(c, slot.spec, t.fn, t.argc)) {','c->r[R_ESP] += 4u + 4u * t.argc;'),
            ('const LeafSlot leaf = g_leaf_slots[idx];','c->r[R_ESP] += leaf.argc == ARGC_CDECL ? 4u : 4u + 4u * leaf.argc;'),
            ('++table[idx].calls;','c->r[R_ESP] += pop;')]:
        kit=once(kit,marker,marker+'\n    S11Frame frame(idx,c);')
        if kit.count(leave)!=1:
            raise ValueError(leave)
        end=kit.index('c->eip = ret_addr;',kit.index(leave))+len('c->eip = ret_addr;')
        kit=kit[:end]+'\n    frame.check(c);'+kit[end:]
    policy=once(policy,'++table[idx].calls;','++table[idx].calls;\n    S11Frame frame(idx,c);')
    policy=once(policy,'c->eip=ret;','c->eip=ret;\n    frame.check(c);')
    marker='            std::fprintf(stderr,"S8_API '
    policy=once(policy,marker,r'''            const auto &audit=s11_slots[&slot-tramps().data()];
            std::fprintf(stderr,"S11_STACK %s %u %u %u %u %u %u %u\n",slot.desc.c_str(),
                unsigned(slot.argc),audit.entered,audit.returned,audit.cleanup,
                audit.bad_stack,audit.bad_registers,audit.bad_thread);
'''+marker)
    return once(policy,'#include "imports.cpp"',kit)


def run(project,after=None):
    from maple_browser import compare
    from maple_config import configure
    source=project/'runtime/import-policy.cpp'
    runtime=project/'tools/vendor/recomp-kit/runtime'
    with tempfile.TemporaryDirectory(prefix='core-maple-stack-') as tmp:
        build=Path(tmp).resolve()
        env=dict(os.environ,TMPDIR=tmp,EMCC_CORES='1',BINARYEN_CORES='1',RECOMP_CORE_ROOT=str(root),
                 RECOMP_KIT_ROOT=str(runtime.parent),PYTHONDONTWRITEBYTECODE='1')
        configure(project,build,env,[])
        commands=json.loads((build/'compile_commands.json').read_text())
        if 'V083_CORE_HEAP:BOOL=ON' not in (build/'CMakeCache.txt').read_text().splitlines():
            raise ValueError('fresh stack probe requires private heap support')
        if ('V083_CORE_TLS:BOOL=ON' not in (build/'CMakeCache.txt').read_text().splitlines()
                or 'core_tls_mutex' not in (build/'generated/s4_kernel32.cpp').read_text()):
            raise ValueError('fresh stack probe requires shared TLS')
        kernel=(build/'generated/s4_kernel32.cpp').read_text()
        if 'core_vm_change(' not in kernel or 'core_duplicate_handle(' not in kernel:
            raise ValueError('fresh stack probe lacks VM or handle support')
        if (root/'runtime/file-kernel.inc').read_text() not in kernel:
            raise ValueError('missing Core file kernel')
        objects=[]
        for suffix in ('recomp_runtime.dir/__/generated/s4_kernel32.cpp.o',
                       'recomp_runtime.dir/__/generated/kernel32_wide.cpp.o','v083-startup.dir/startup.cpp.o',
                       'recomp_runtime.dir/__/generated/s6_user32_vcl.cpp.o',
                       'v083-startup.dir/clipboard.cpp.o','/generated/s4_waveout.cpp.o',
                       'recomp_runtime.dir/__/generated/crt_cpp.cpp.o',
                       'recomp_runtime.dir/__/generated/crt_stdio.cpp.o',
                       'v083-startup.dir/nls.cpp.o','backends/audio/miles.cpp.o',
                       'recomp_runtime.dir/__/generated/registry.cpp.o',
                       'recomp_runtime.dir/__/generated/memory.cpp.o',
                       'recomp_runtime.dir/__/generated/oleaut32.cpp.o',
                       'recomp_runtime.dir/__/generated/msvc_eh.cpp.o','import-policy.cpp.o'):
            entry,=[x for x in commands if x['output'].endswith(suffix)]
            obj=entry['output']
            objects.append(obj)
            args=shlex.split(entry['command'])
            subprocess.run(args,cwd=entry['directory'],check=True,env=env)
        # Only the dispatcher differs between links. The other units
        # supply the current startup counter protocol and its dependencies.
        control=build/'control'
        for item in objects:
            (control/item).parent.mkdir(parents=True,exist_ok=True)
            (control/item).hardlink_to(build/item)
        (build/obj).unlink()
        private=build/source.name
        private.write_text(instrument((runtime/'imports.cpp').read_text(),source.read_text()))
        args[args.index(str(source))]=str(private)
        args[1:1]=['-iquote',str(runtime),'-iquote',str(source.parent)]
        subprocess.run(args,cwd=entry['directory'],check=True,env=env)
        data=compare(project,build,objects,reference_dir=control,replay_clock=True,stack=True)
        if after:
            after(build,data)
        return data


if __name__=='__main__':
    from tools.maple_stacks import fingerprints,summarize
    project=Path(sys.argv[1]).resolve()
    hashes=fingerprints(project)
    data=run(project)
    if hashes!=fingerprints(project):
        raise ValueError('changed stack fixture')
    print([x for x in data['stacks'] if x.split()[3]!=x.split()[4] or not x.endswith(' 0 0 0')][:12])
    report=summarize(data)
    report['sources']=hashes
    print(len(report['slots']),'slots',sum(x[2] for x in report['slots'].values()),'normal returns')
    with Path(sys.argv[2]).open('x') as out:
        json.dump(report,out,indent=2,sort_keys=True)
        out.write('\n')
