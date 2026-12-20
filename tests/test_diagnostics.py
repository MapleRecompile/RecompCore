import unittest
from recompcore.pe import Module
from recompcore.diagnostics import decode

class Stops(unittest.TestCase):
    def test_formats(self):
        def read(raw):
            return decode(raw,[Module('a','a'*64,4096,1024)],'b'*64,'boot',1)
        a=read('S3_STOP unknown_indirect_jump 00001008')
        b=read(dict(reason='guest fault 6',regs=['0']*8+['1008'],last='1004',callers=[[0,1],[2,4100]]))
        self.assertEqual(a.key,b.key)
        self.assertEqual((b.rva,b.caller,b.stack),(8,4100,((2,4100),)))
        self.assertEqual(read('S3_STOP untranslated_pc 00000000').category,'memory')
        self.assertEqual(read('S3_STOP unimplemented_import 00001008').category,'win32')
