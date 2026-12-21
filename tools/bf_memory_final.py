"""Compare the Final Memory.dll leaf exports with a separate i386 execution."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

TYPES={'addMemoryName':('int',1),'get_total_bytes_allocated':('int',0),
       'get_total_allocation_call_count':('int',0),'get_accumulated_allocation_call_count':('int',0),
       'get_accumulated_bytes_allocated':('__int64',0),'register_err_callback':('void',1),
       'memory_update_modules':('void',1),'nextPhysicFrame':('void',0),'nextVisualFrame':('void',0)}


def original(project,maple):
    # common selects the consumer working directory. Only import in this subprocess.
    sys.path[:0]=[str(project/'tools'),str(maple/'tools/vendor')]
    from common import BASE,module
    import pefile
    from unicorn import Uc,UC_ARCH_X86,UC_MODE_32,UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE,UC_MEM_READ
    from unicorn import x86_const as x86
    regs=[getattr(x86,'UC_X86_REG_'+key) for key in 'EAX ECX EDX EBX ESP EBP ESI EDI EIP'.split()]
    dll='Memory.dll'
    base,sp,ret=BASE[dll],0xefffe00,0xfdfff00
    data=module(dll).read_bytes()
    cases=[]
    with pefile.PE(data=data) as pe:
        if pe.FILE_HEADER.Machine!=0x14c:raise ValueError('expected i386 Memory.dll')
        pe.relocate_image(base)
        image=pe.get_memory_mapped_image()
        for sym in pe.DIRECTORY_ENTRY_EXPORT.symbols:
            if not sym.name or sym.forwarder:continue
            api=sym.name.decode()
            key=api[1:].split('@')[0]
            if key not in TYPES:continue
            kind,words=TYPES[key]
            pc=base+sym.address
            for i,value in enumerate((0,0x3000,0xffffffff)):
                cpu=Uc(UC_ARCH_X86,UC_MODE_32)
                cpu.mem_map(base,(len(image)+4095)&~4095)
                cpu.mem_write(base,image)
                cpu.mem_map(sp&~4095,4096)
                args=[value]*words
                cpu.mem_write(sp,b''.join(v.to_bytes(4,'little') for v in (ret,*args)))
                before=[(0x81a34567+0x12345*j)^(i*0x55555555) for j in range(8)]+[pc]
                before[4]=sp
                for reg,v in zip(regs,before):cpu.reg_write(reg,v)
                accesses=[]
                cpu.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,
                             lambda uc,op,addr,size,v,user:accesses.append((op,addr,size)))
                cpu.emu_start(pc,ret,count=4)
                after=[cpu.reg_read(reg) for reg in regs]
                expected=before.copy()
                expected[4],expected[8]=sp+4,ret
                if kind!='void':expected[0]=0
                if kind=='__int64':expected[2]=0
                if after!=expected or accesses!=[(UC_MEM_READ,sp,4)]:
                    raise ValueError('unexpected Final memory behavior '+api)
                cases.append(dict(api=api,rva=sym.address,args=args,before=before,after=after))
    if len(cases)!=3*len(TYPES):raise ValueError('incomplete memory cases')
    return dict(base=base,sp=sp,ret=ret,cases=cases,sha256=hashlib.sha256(data).hexdigest())


def collect(project,maple):
    payload=subprocess.check_output([sys.executable,'-B',Path(__file__).resolve(),project.resolve(),maple.resolve()])
    vectors=json.loads(payload)
    return dict(reference=vectors,replay=replay(project,vectors))


def replay(project,vectors):
    # Replay the archived CPU observations without requiring JIT support.
    payload=json.dumps(vectors,sort_keys=True).encode()
    driver=project/'tests/memory_final.mjs'
    small,large=[json.loads(subprocess.check_output(['node',driver.resolve(),str(step)],input=payload,
                                                  cwd=project,timeout=60)) for step in (1,4096)]
    if small!=large:raise ValueError('divergent Memory.dll execution')
    return dict(**small,vectors=hashlib.sha256(payload).hexdigest(),
                test=hashlib.sha256(Path(__file__).read_bytes()+driver.read_bytes()).hexdigest())


def attach(rows,archive,fixture,memory):
    vectors,actual=archive['reference'],archive['replay']
    if (vectors['sha256']!=fixture['import_kinds']['memory.dll']['sha256']
            or actual['wasm']!=fixture['wasm'] or not re.fullmatch('[0-9a-f]{64}',actual['trace'])
            or actual['vectors']!=hashlib.sha256(json.dumps(vectors,sort_keys=True).encode()).hexdigest()):
        raise ValueError('wrong Final memory build or CPU vectors')
    targets={r['api']:r for r in rows if r['project']=='ReBF2' and r['dll']=='memory.dll' and r.get('abi_only')}
    if (set(targets)!=actual['counts'].keys() or len(targets)!=len(TYPES)
            or {a[1:].split('@')[0] for a in targets}!=TYPES.keys()
            or len(vectors['cases'])!=len(targets)*3):
        raise ValueError('incomplete Final memory inventory')
    for api,row in targets.items():
        kind,words=TYPES[api[1:].split('@')[0]]
        entry=memory['entries'][api]
        cases=[c for c in vectors['cases'] if c['api']==api]
        if (row.get('convention')!='cdecl' or row.get('words')!=words or row.get('returns')!=kind
                or row.get('argument_bits')!=[32]*words or row.get('calls') or row.get('isolated')
                or row['abi_only']!=f"memory_exports.mjs ({entry['calls']})"
                or actual['counts'][api]!=3 or any(c['rva']!=entry['rva'] for c in cases)
                or [c['args'] for c in cases]!=[[v]*words for v in (0,0x3000,0xffffffff)]):
            raise ValueError('changed Final export '+api)
        row['isolated']=row.pop('abi_only')+' + memory_final.mjs (3)'
        result={'int':'EAX zero','__int64':'EDX:EAX zero','void':'no register output'}[kind]
        row['scope']=('Locked Final x86 vs Wasm, '+result+'. GPRs, return PC, caller stack, input and image checks. '
                      'Accounting and callbacks disabled in original. No flags or debug-build coverage.')


if __name__=='__main__':
    print(json.dumps(original(*map(Path,sys.argv[1:])),sort_keys=True))
