"""Convert browser fault records to bounded, versioned observations."""
from dataclasses import dataclass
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

    @property
    def key(self):
        return self.build,self.image,self.module,self.rva,self.category


def decode(raw, modules, build, scenario, step, seed=0):
    if isinstance(raw,str):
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
                break
            if line.startswith('S3_REG '):
                regs=line.split()[1:9]
                if len(regs)!=8:
                    raise ValueError('incomplete registers')
                raw['regs']=regs+([eip] if eip else [])
            if line.startswith('S3_STACK '):
                raw['callers']=list(enumerate(line.split()[1:9]))
    reason = raw['reason']
    regs = tuple(word(n) for n in raw.get('regs',[])[:9])
    target = word(regs[8] if reason=='guest fault 6' and len(regs)==9 else raw['target'])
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
    return Fault(build,m.digest if m else '',m.name if m else '',m.rva(target) if m else None,
                 category,reason,target,word(raw['last']) if raw.get('last') is not None else None,
                 scenario,step,raw.get('thread'),regs,stack,seed)
