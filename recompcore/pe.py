"""PE32 adapters for the pinned translator. Addresses in manifests are RVAs."""
from dataclasses import dataclass
from hashlib import sha256
import struct


@dataclass(frozen=True)
class Module:
    name: str
    digest: str
    base: int
    size: int

    def __post_init__(self):
        if not 0 <= self.base < self.base + self.size <= 2**32:
            raise ValueError('invalid wasm32 address range')

    def va(self, rva):
        if not 0 <= rva < self.size:
            raise ValueError(f'{self.name}: outside image')
        return self.base + rva

    def rva(self, va):
        self.va(va - self.base)
        return va - self.base


def load_image(kit, path, base=None):
    image = kit.Image(path, base=base)
    image.core_module = Module(path.name, sha256(path.read_bytes()).hexdigest(), image.base, image.size)
    return image


def highlow(image):
    """Return all HIGHLOW sites, including duplicate target addresses."""
    pos, size = image.reloc_dir
    end = pos + size
    if not 0 <= pos <= end <= len(image.data):
        raise ValueError('invalid relocation directory')
    while pos < end:
        if end - pos < 8:
            raise ValueError('truncated relocation block')
        page, length = struct.unpack_from('<II', image.data, pos)
        if length < 8 or length % 2 or pos + length > end:
            raise ValueError('invalid relocation size')
        for value, in struct.iter_unpack('<H', image.data[pos+8:pos+length]):
            if value >> 12 == 3:
                rva = page + (value & 4095)
                if rva + 4 > len(image.data):
                    raise ValueError('relocation outside image')
                yield rva
        pos += length


def imports(pe, preferred_base):
    return [[item.address - preferred_base, dll.dll.decode(),
             item.name.decode() if item.name else item.ordinal]
            for dll in getattr(pe, 'DIRECTORY_ENTRY_IMPORT', ()) for item in dll.imports]


def exports(pe):
    return sorted((item.ordinal, item.address, item.name, item.forwarder)
                  for item in getattr(getattr(pe, 'DIRECTORY_ENTRY_EXPORT', None), 'symbols', ()))
