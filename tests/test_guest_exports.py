import unittest
from tools.guest_exports import annotate,bf_exports


class GuestExports(unittest.TestCase):
    def test_generated(self):
        data='Export exports_1[] = {{12, "Go", 1},{15, nullptr, 2},};\n'+\
             '{"Demo.dll", 1024, 32, 8, imports_1, 0, exports_1, 2}'
        self.assertEqual(bf_exports(data),{'demo.dll':{'Go':12,'#1':12,'#2':15}})
        for bad in [data.replace('nullptr','"Go"'),data.replace('exports_1, 2','exports_1, 3')]:
            with self.assertRaises(ValueError):
                bf_exports(bad)

    def test_visibility(self):
        row=dict(project='ReMaple',api='_AIL_test@8',dll='mss32.dll',calls={},owners=['exe'],resolved={})
        tables={'ReMaple':{'mss32.dll':{'_AIL_test@8':10}}}
        host=dict(row,candidate='host')
        lookup=dict(row,owners=[])
        called=dict(row,calls={'test':1})
        annotate([host,lookup,called,row],tables)
        self.assertEqual(host['candidate'],'host')
        for skipped in (lookup,called,host):
            self.assertNotIn('guest_export',skipped)
        self.assertIn('guest_export',row)
        self.assertNotIn('candidate',row)
        self.assertEqual((row['convention'],row['words']),('stdcall',2))
        self.assertNotIn('argument_bits',row)

    def test_data_imports(self):
        from tools.guest_exports import annotate_data
        row=dict(project='ReBF2',dll='dice_py.dll',api='PyInt_Type',owners=['BF2.exe'],calls={})
        report={'dice_py.dll':dict(data=['PyInt_Type'])}
        for patch in (dict(calls={'test':1}),dict(convention='cdecl'),dict(words=0),
                      dict(project='ReMaple'),dict(owners=[])):
            with self.assertRaises(ValueError):
                annotate_data([dict(row,**patch)],report)
        annotate_data([row],report)
        self.assertIn('data export',row['declaration'])
        self.assertNotIn('convention',row)
