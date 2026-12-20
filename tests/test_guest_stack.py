import unittest

from tools.guest_stack import attach,caller_words


class GuestStack(unittest.TestCase):
    def test_caller(self):
        call=b'\xff\x15\x34\x12\0\0'
        self.assertEqual(caller_words(call+b'\x59\xc3',0x1234),1)
        self.assertEqual(caller_words(call+b'\x59\x59\xc2\x08\0',0x1234),2)
        self.assertEqual(caller_words(call+b'\x83\xc4\x10',0x1234),4)
        for code in [b'',call+b'\xc3',call+b'\x59\xc3'+call+b'\x83\xc4\x10']:
            with self.assertRaises(ValueError):
                caller_words(code,0x1234)

    def test_frame(self):
        row=dict(guest_export=True,dll='ijl15.dll',api='ijlRead')
        frame=dict(pop=8,entry='558bec',ebp_reads=[8,12])
        for bad in [dict(pop=0),dict(pop=4),dict(ebp_reads=[12]),dict(entry='90')]:
            with self.assertRaises(ValueError):
                attach(row,dict(frame,**bad))
        attach(row,frame)
        self.assertEqual((row['convention'],row['words']),('stdcall',2))
        self.assertNotIn('argument_bits',row)

    def test_plain_return(self):
        row=dict(guest_export=True,dll='a',api='x')
        attach(row,dict(pop=0,entry='558bec',ebp_reads=[]))
        self.assertNotIn('convention',row)
        attach(row,dict(pop=0,entry='558bec',ebp_reads=[8]))
        self.assertEqual(row['convention'],'cdecl')
        self.assertNotIn('words',row)
