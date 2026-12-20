"""x86 import contracts. A registered shim does not prove API semantics."""
from dataclasses import dataclass
from pathlib import Path
import re


@dataclass(frozen=True)
class Contract:
    convention: str
    words: int | None
    implementation: str
    returns: str = 'unknown'
    error: str = 'unknown'
    blocking: bool | None = None
    thread: str = 'guest'
    browser: str = 'unknown'
    status: str = 'unverified'

    def check(self, before, after):
        if self.convention == 'cdecl':
            pop = 0
        elif self.convention == 'stdcall' and self.words is not None:
            pop = self.words
        else:
            raise ValueError('unknown signature')
        if after != (before + 4 + 4*pop) & 0xffffffff:
            raise ValueError('unbalanced x86 stack')


class Registry(dict):
    def register(self, dll, api, contract):
        key = (dll.lower(), api)
        if key in self:
            raise ValueError(('duplicate' if self[key] == contract else 'conflict', key))
        self[key] = contract

    def resolve(self, dll, api):
        return self[dll.lower(), api]


def kit_registry(runtime: Path):
    table = Registry()
    table.duplicates = set()
    # Read literal ImportShim rows only. Conditional and generated rows require evidence.
    pattern = re.compile(r'^\s*\{\s*"([^"]+\.dll)",\s*"([^"]+)",\s*(\d+|ARGC_CDECL|ARGC_UNKNOWN),\s*(\w+)\s*\}', re.I | re.M)
    for source in sorted(runtime.glob('*.cpp')):
        for dll, api, arg, fn in pattern.findall(source.read_text()):
            if re.fullmatch('ord[0-9]+', api):
                api = '#'+api[3:]
            cc = 'stdcall' if arg.isdigit() else 'cdecl' if arg == 'ARGC_CDECL' else 'unknown'
            contract = Contract(cc, int(arg) if arg.isdigit() else None,
                           source.name+'::'+fn, status='stub' if fn in ('nullptr','NULL','0') else 'unverified')
            key = dll.lower(), api
            if key in table:
                table.duplicates.add(key)
                if table[key] != contract:
                    table[key] = Contract('unknown', None, 'multiple definitions', status='conflict')
            else:
                table.register(dll, api, contract)
    return table
