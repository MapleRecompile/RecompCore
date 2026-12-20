import unittest
from tools.api_ledger import attach_dispatch,CRT_SCOPE,ROOT
from tools.crt_aliases import ENTRIES,attach_crt_aliases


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

    def test_bindings(self):
        rows=[]
        for legacy in (False,True):
            for name,(_,_,_,width,result,_) in ENTRIES.items():
                if legacy and name not in ('sqrt','floor','_finite') or not legacy and name=='sqrt':
                    continue
                entry=dict(alias_of='msvcr80.dll!'+name,table='media_crt' if legacy else 'vc71_crt')
                rows.append(dict(project='ReMaple',dll='msvcrt.dll' if legacy else 'msvcr71.dll',
                                 api=name,project_bindings=[entry],words=width,returns=result,
                                 convention='cdecl',argument_bits=[64] if name in ('floor','sqrt','ceil','_finite') else [32]*width))
        runtime=ROOT/'vendor/recomp-kit/runtime'
        with self.assertRaisesRegex(ValueError,'missing CRT alias evidence'):
            attach_crt_aliases(rows,runtime,runtime,{})
        def verify(data):
            attach_crt_aliases(data,runtime,runtime,dict(io=True,registration=True))
        verify(rows)
        self.assertEqual(len(rows),22)
        self.assertTrue(all('isolated' in row for row in rows))
        for patch in (dict(convention='stdcall'),dict(words=3),dict(argument_bits=[64]),
                      dict(duplicate=True),dict(project_bindings=[])):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                verify([dict(rows[0],**patch),*rows[1:]])
        with self.assertRaises(ValueError):
            verify(rows[:-1])
