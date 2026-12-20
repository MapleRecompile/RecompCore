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

    def test_stop_context(self):
        log=('S3_STOP untranslated_pc 00001010 00001000\nS3_STACK 00001018\n'
             'S3_STOP unknown_indirect_call 00001008 00001004 fn\n'
             'S3_REG 00000001 00000002 00000003 00000004 00000005 00000006 00000007 00000008 fs=0\n'
             'S3_STACK 00000000 0000100c ffffffff\nS3_COUNTER instructions=1 fallback=0')
        fault=decode(log,[Module('a','a'*64,4096,1024)],'b'*64,'boot',2)
        self.assertEqual((fault.target,fault.caller),(4104,4100))
        self.assertEqual(fault.stack,((1,4108),))
        self.assertEqual(fault.registers,(*range(1,9),4100))
