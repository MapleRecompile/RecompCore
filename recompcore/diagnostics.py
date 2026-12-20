"""Convert browser fault records to bounded, versioned observations."""
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import tempfile
import re

MISSING = {'guest fault 6','untranslated_pc','untranslated_dll_entry',
           'unknown_indirect_call','unknown_indirect_jump'}
CATEGORIES = {'unimplemented_import':'win32','unreviewed_import':'win32',
              'unsupported_instruction':'translator','changed_or_unmapped_code':'memory',
              'bad_import_trampoline':'callback','unexpected_call_return':'stack',
              'timeout':'scheduler','deadlock':'scheduler','gpu_validation':'gpu'}


def word(value):
    n = int(value,16) if isinstance(value,str) else value
    if type(n) is not int or not 0 <= n < 2**32:
        raise ValueError('invalid x86 word')
    return n


@dataclass(frozen=True)
class Fault:
    build: str
    image: str
    module: str
    rva: int | None
    category: str
    reason: str
    target: int
    caller: int | None
    scenario: str
    step: int
    thread: int | None
    registers: tuple
    stack: tuple
    seed: int
    transfer: str = 'dispatch'
    instructions: int | None = None

    @property
    def key(self):
        return self.build,self.image,self.module,self.rva,self.category


def last_stop(raw):
    # Use only the last stop. Never attach registers from a previous run.
    _, marker, block = ('\n'+raw).rpartition('\nS3_STOP ')
    match = re.match(r'(\w+) ([\da-fA-F]{8})\b(?: ([\da-fA-F]{8})\b)?',block)
    if not marker or not match:
        raise ValueError('no guest stop')
    raw = dict(reason=match[1],target=match[2])
    eip = match[3]
    if eip and word(eip)!=word(match[2]):
        raw['last']=eip
    for line in block.splitlines()[1:]:
        if line.startswith('S3_COUNTER '):
            count=re.match(r'S3_COUNTER instructions=(\d+)\b', line)
            if count:
                raw['instructions']=int(count[1])
            break
        if line.startswith('S3_BUILD '):
            if 'build' in raw or not re.fullmatch(r'S3_BUILD [a-f0-9]{64}',line):
                raise ValueError('invalid build observation')
            raw['build']=line.split()[1]
        if line.startswith('S3_THREAD '):
            raw['thread']=int(line.split()[1])
        if line.startswith('S3_REG '):
            regs=line.split()[1:9]
            if len(regs)!=8:
                raise ValueError('incomplete registers')
            raw['regs']=regs+([eip] if eip else [])
        if line.startswith('S3_STACK '):
            raw['callers']=list(enumerate(line.split()[1:9]))
    return raw


def decode(raw, modules, build, scenario, step, seed=0):
    if isinstance(raw,str):
        raw=last_stop(raw)
    modules=tuple(modules)
    if not isinstance(scenario,str) or not scenario.strip() or len(scenario)>160:
        raise ValueError('invalid scenario')
    if type(step) is not int or step<0 or type(seed) is not int:
        raise ValueError('invalid replay parameters')
    if raw.get('build',build)!=build:
        raise ValueError('stale observation')
    reason = raw['reason']
    regs = tuple(word(n) for n in raw.get('regs',[])[:9])
    target = word(regs[8] if reason=='guest fault 6' and len(regs)==9 else raw['target'])
    if 'target' in raw and word(raw['target'])!=target:
        raise ValueError('contradictory guest targets')
    owners = [m for m in modules if m.base <= target < m.base+m.size]
    if len(owners)>1:
        raise ValueError('ambiguous image')
    m = owners[0] if owners else None
    if not re.fullmatch('[0-9a-f]{64}',build) or (m and not re.fullmatch('[0-9a-f]{64}',m.digest)):
        raise ValueError('missing build or image digest')
    category = CATEGORIES.get(reason,'unknown')
    if reason in MISSING:
        category = 'candidate' if m and target else 'memory'
    stack = tuple((word(i),word(pc)) for i,pc in raw.get('callers',[])[:16]
                  if any(mod.base<=word(pc)<mod.base+mod.size for mod in modules))
    transfer={'unknown_indirect_call':'indirect_call','unknown_indirect_jump':'indirect_jump',
              'untranslated_dll_entry':'dll_entry'}.get(reason,'dispatch' if reason in MISSING else 'stop')
    if 'transfer' in raw:
        if raw['transfer'] not in {'direct_call','direct_jump','callback','vtable','jump_table',
                                   'indirect_call','indirect_jump','dll_entry','dispatch'}:
            raise ValueError('unknown transfer evidence')
        transfer=raw['transfer']
    thread=raw.get('thread')
    instructions=raw.get('instructions',raw.get('steps'))
    if instructions is not None and (type(instructions) is not int or instructions<0):
        raise ValueError('invalid instruction counter')
    return Fault(build,m.digest if m else '',m.name if m else '',m.rva(target) if m else None,
                 category,reason,target,word(raw['last']) if raw.get('last') is not None else None,
                 scenario,step,word(thread) if thread is not None else None,regs,stack,seed,transfer,instructions)


def record_fault(folder, fault):
    """Keep one immutable first observation per versioned target across processes."""
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    key=fault.key if fault.rva is not None else (*fault.key,fault.reason,fault.target)
    name=hashlib.sha256(json.dumps(key).encode()).hexdigest()+'.json'
    dest=folder/name
    with tempfile.NamedTemporaryFile(mode='w',dir=folder,delete=False) as stream:
        temp=Path(stream.name)
        try:
            json.dump(asdict(fault),stream,sort_keys=True)
            stream.flush()
            try:
                os.link(temp,dest)
            except FileExistsError:
                if dest.is_symlink() or not dest.is_file():
                    raise ValueError('invalid diagnostic path')
                saved=json.loads(dest.read_text())
                if any(saved[k]!=getattr(fault,k) for k in ('build','image','module','rva','category','target')):
                    raise ValueError('inconsistent diagnostic')
        finally:
            temp.unlink(missing_ok=True)
    return dest
