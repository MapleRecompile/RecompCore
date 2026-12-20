import struct
import unittest
from types import SimpleNamespace
from recompcore.pe import Module, highlow

class TestImage(unittest.TestCase):
    def test_ranges(self):
        for addr in (0, 0xfffff000):
            mod = Module('m','hash',addr,4096)
            self.assertEqual(mod.rva(mod.va(4095)),4095)
            with self.assertRaises(ValueError): mod.va(4096)
            with self.assertRaises(ValueError): mod.rva(addr-1)
        with self.assertRaises(ValueError): Module('m','hash',2**32-1,2)

    def test_relocations(self):
        image=SimpleNamespace(reloc_dir=(0,14),data=struct.pack('<IIHHH',0,14,0x3001,0,0x3006))
        self.assertEqual(list(highlow(image)),[1,6])
        for n in [1,13,15]:
            image.reloc_dir=(0,n)
            with self.assertRaises(ValueError): list(highlow(image))
