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
IMPORT_STOPS = {'unimplemented_import','unreviewed_import'}
CATEGORIES = {**dict.fromkeys(IMPORT_STOPS,'win32'),'invalid_import_name':'win32',
              'guest fault 7':'stack','guest fault 2':'callback','guest fault 3':'arithmetic',
              'blocked guest callback':'scheduler','budget':'scheduler',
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
    interface: str | None = None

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
    if raw['reason'] in IMPORT_STOPS:
        name=block[match.end():].partition('\n')[0].strip()
        if name:
            raw['interface']=name
    eip = match[3]
    if eip and word(eip)!=word(match[2]):
        raw['last']=eip
    seen=set()
    for line in block.splitlines()[1:]:
        label=line.partition(' ')[0]
        if label in ('S3_THREAD','S3_REG','S3_STACK'):
            if label in seen:
                raise ValueError('ambiguous stop field '+label)
            seen.add(label)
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
            if not re.fullmatch(r'S3_THREAD [0-9]+',line):
                raise ValueError('invalid thread observation')
            raw['thread']=int(line.split()[1])
        if line.startswith('S3_REG '):
            fields=line.split()[1:]
            regs=fields[:8]
            if (len(regs)!=8 or any(not re.fullmatch('[0-9a-fA-F]{8}',v) for v in regs)
                    or any(not re.fullmatch(r'(?:fs|flags)=[0-9a-fA-F]{1,8}',v) for v in fields[8:])):
                raise ValueError('invalid register observation')
            raw['regs']=regs+([eip] if eip else [])
        if line.startswith('S3_STACK '):
            words=line.split()[1:]
            if not 1<=len(words)<=8 or any(not re.fullmatch('[0-9a-fA-F]{8}',v) for v in words):
                raise ValueError('invalid stack observation')
            raw['callers']=list(enumerate(words))
    return raw


def transfer_kind(reason,provided=None):
    kind={'unknown_indirect_call':'indirect_call','unknown_indirect_jump':'indirect_jump',
          'untranslated_dll_entry':'dll_entry'}.get(reason,'dispatch' if reason in MISSING else 'stop')
    if provided is None:
        return kind
    if provided not in ('direct_call','direct_jump','callback','vtable','jump_table',
                        'indirect_call','indirect_jump','dll_entry','dispatch'):
        raise ValueError('unknown transfer evidence')
    if ((kind=='indirect_call' and provided not in ('indirect_call','callback','vtable'))
            or (kind=='indirect_jump' and provided not in ('indirect_jump','jump_table','vtable'))
            or (kind=='dll_entry' and provided!='dll_entry')):
        raise ValueError('contradictory transfer evidence')
    return provided


def decode(raw, modules, build, scenario, step, seed=0):
    if isinstance(raw,str):
        raw=last_stop(raw)
    if not isinstance(raw,dict) or 'reason' not in raw:
        raise ValueError('invalid stop record')
    modules=tuple(modules)
    if not isinstance(scenario,str) or not scenario.strip() or len(scenario)>160:
        raise ValueError('invalid scenario')
    if type(step) is not int or step<0 or type(seed) is not int:
        raise ValueError('invalid replay parameters')
    if 'seed' in raw and (type(raw['seed']) is not int or raw['seed']!=seed):
        raise ValueError('guest seed mismatch')
    if raw.get('build',build)!=build:
        raise ValueError('stale observation')
    reason = raw['reason']
    if not isinstance(reason,str):
        raise ValueError('invalid stop reason')
    interface=raw.get('interface')
    bf_stop = reason.startswith(('guest fault ','unimplemented ')) or reason in ('blocked guest callback','budget')
    if reason.startswith('unimplemented '):
        # BF2's old diagnostic includes argument values. Never journal them.
        interface=reason[len('unimplemented '):].partition(' args ')[0]
        reason='unimplemented_import'
    if interface is not None and (reason not in IMPORT_STOPS or not isinstance(interface,str)
            or len(interface)>255 or not re.fullmatch(r'[a-zA-Z0-9_.-]+![!-~]+',interface)):
        raise ValueError('invalid import observation')
    if not re.fullmatch(r'[a-zA-Z0-9_ ]{1,96}',reason):
        raise ValueError('invalid stop reason')
    registers=raw.get('regs',())
    callers=raw.get('callers',())
    # A string is sliceable too, but its ninth character is never a guest EIP.
    if not isinstance(registers,(list,tuple)) or not isinstance(callers,(list,tuple)):
        raise ValueError('invalid stop snapshot')
    regs=tuple(word(n) for n in registers[:9])
    # For S3, EIP may be the caller. Only BF2 stops use EIP as the target.
    if 'target' not in raw and not (bf_stop and len(regs)==9):
        raise ValueError('missing guest target')
    target = word(regs[8] if bf_stop and len(regs)==9 else raw['target'])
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
    stack=[]
    for pair in callers[:16]:
        if not isinstance(pair,(list,tuple)) or len(pair)!=2:
            raise ValueError('invalid stack observation')
        index,pc=map(word,pair)
        if any(mod.base<=pc<mod.base+mod.size for mod in modules):
            stack.append((index,pc))
    transfer=transfer_kind(reason,raw.get('transfer'))
    thread=raw.get('thread')
    instructions=raw.get('instructions',raw.get('steps'))
    if instructions is not None and (type(instructions) is not int or instructions<0):
        raise ValueError('invalid instruction counter')
    caller=word(raw['last']) if raw.get('last') is not None else None
    if bf_stop and caller==0 and instructions==0:
        caller=None
    return Fault(build,m.digest if m else '',m.name if m else '',m.rva(target) if m else None,
                 category,reason,target,caller,
                 scenario,step,word(thread) if thread is not None else None,regs,tuple(stack),seed,transfer,instructions,interface)


def record_fault(folder, fault):
    """Keep one immutable first observation per versioned target across processes."""
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    key=fault.key if fault.rva is not None else (*fault.key,fault.reason,fault.target)
    if fault.interface is not None:
        key=(*key,fault.interface)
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
                if saved.get('interface')!=fault.interface or any(saved[k]!=getattr(fault,k)
                        for k in ('build','image','module','rva','category','target')):
                    raise ValueError('inconsistent diagnostic')
        finally:
            temp.unlink(missing_ok=True)
    return dest
