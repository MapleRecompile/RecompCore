import unittest
from tools.api_ledger import attach_dispatch,check_called_shape,CRT_SCOPE,ROOT
from tools.crt_aliases import ENTRIES,LEGACY,VARARGS,attach_crt_aliases


class LegacyCrt(unittest.TestCase):
    def test_parity_and_dispatch(self):
        key='msvcr71.dll!free'
        row=dict(dll='msvcr71.dll',api='free',candidate='web/boot.mjs',words=1,
                 convention='cdecl',scope='Heap.',isolated='import_parity.mjs (4)')
        probe=dict(wasm='build',audited=[])
        sample=dict(wasm='build',counts={key:3},words={key:1},trace='a'*64)
        fixture=dict(counts={'MSVCR71.dll!free':4},crt=sample)
        attach_dispatch({key:row},probe,fixture,'crt',CRT_SCOPE)
        self.assertEqual(row['isolated'],'import_parity.mjs (4) + crt_dispatch.mjs (3)')
        with self.assertRaises(ValueError):
            attach_dispatch({key:row},probe,fixture,'crt',CRT_SCOPE)

    def test_legacy_wide_print_prefix(self):
        row=dict(project='ReBF2',dll='msvcr71.dll',api='swprintf',words=None,
                 convention='cdecl',argument_bits=[32,32],returns='int',
                 declaration='Wine 10 + MinGW i686 fixed prefix')
        check_called_shape(row,partial=True)
        for change in [dict(argument_bits=[32,32,32]),dict(argument_bits=[64]),
                       dict(api='sprintf'),dict(declaration='MinGW i686 cdecl/3+...')]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                check_called_shape(dict(row,**change),partial=True)

    def test_delete_declarations(self):
        from tools.msvc_signatures import annotate
        for name,op in [('??3@YAXPAX@Z','delete'),('??_V@YAXPAX@Z','delete[]')]:
            table={name:'void __cdecl operator '+op+'(void *)'}
            row=dict(project='ReMaple',dll='msvcr71.dll',api=name,owners=['test.dll'],
                     convention='cdecl',argument_bits=[32],words=1,returns='void',calls={})
            with self.assertRaises(ValueError):
                annotate([dict(row,returns='int')],table)
            annotate([row],table)
            self.assertEqual(row['declaration'],'llvm-undname i686 cdecl/1')

    def test_bindings(self):
        rows=[]
        for legacy in (False,True):
            for name,(_,_,_,width,result,_) in ENTRIES.items():
                if legacy and name not in LEGACY or not legacy and name=='sqrt':
                    continue
                entry=dict(alias_of='msvcr80.dll!'+name,table='media_crt' if legacy else 'vc71_crt')
                rows.append(dict(project='ReMaple',dll='msvcrt.dll' if legacy else 'msvcr71.dll',
                                 api=name,project_bindings=[entry],words=width,returns=result,
                                 convention='cdecl',argument_bits=[64] if name in ('floor','sqrt','ceil','_finite') else [32]*VARARGS.get(name,width)))
        runtime=ROOT/'vendor/recomp-kit/runtime'
        with self.assertRaisesRegex(ValueError,'missing CRT alias evidence'):
            attach_crt_aliases(rows,runtime,runtime,{})
        def verify(data):
            attach_crt_aliases(data,runtime,runtime,dict(io=True,registration=True))
        verify(rows)
        self.assertEqual(len(rows),34)
        self.assertTrue(all('isolated' in row for row in rows))
        by_name={r['api']:r for r in rows}
        self.assertEqual(by_name['fprintf']['browser'],'filesystem')
        self.assertEqual(by_name['sprintf']['browser'],'none')
        self.assertIsNone(by_name['_snprintf']['words'])
        self.assertEqual(by_name['_snprintf']['argument_bits'],[32]*3)
        self.assertEqual(by_name['_vsnprintf']['words'],4)
        self.assertIn('delete_',by_name['??_V@YAXPAX@Z']['crt_location'])
        for patch in (dict(convention='stdcall'),dict(words=3),dict(argument_bits=[64]),
                      dict(duplicate=True),dict(project_bindings=[])):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                verify([dict(rows[0],**patch),*rows[1:]])
        with self.assertRaises(ValueError):
            verify(rows[:-1])
