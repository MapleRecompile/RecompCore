import unittest
from tools.api_ledger import check_called_shape,checked_blocking
from tools.crt_objects import ENTRIES,attach


class ObjectContracts(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(project='ReBF2',dll='msvcr71.dll',api=name,owners=['msvcp71.dll'],
                        convention=s.cc,words=s.words,argument_bits=[32]*s.words,
                        returns=s.result if name!='_callnewh' else None,
                        candidate='web/boot.mjs',calls={},declaration='test')
                   for name,s in ENTRIES.items()]
        self.report=dict(wasm='fixture',trace='1'*64,
                         methods={name:dict(cc=s.cc,words=s.words,count=1) for name,s in ENTRIES.items()})

    def test_objects(self):
        attach(self.rows,self.report,'fixture')
        for row in self.rows:
            check_called_shape(row,partial=True)
            self.assertEqual(checked_blocking(row,partial=True),
                             'callback: new handler' if row['api']=='_callnewh' else False)

    def test_drift(self):
        for patch in [dict(candidate='other'),dict(returns='unknown'),dict(convention='stdcall'),
                      dict(calls={'cold':1}),dict(duplicate=True),dict(argument_bits=[64])]:
            with self.assertRaises(ValueError):
                attach([dict(row,**patch) for row in self.rows],self.report,'fixture')
        with self.assertRaises(ValueError):
            attach(self.rows,self.report,'wrong')
        with self.assertRaises(ValueError):
            attach(self.rows[:-1],self.report,'fixture')
        key=next(iter(ENTRIES))
        for patch in [dict(cc='cdecl'),dict(count=0),dict(words=99)]:
            report=self.report['methods']
            bad=dict(report,**{key:dict(report[key],**patch)})
            with self.assertRaises(ValueError):
                attach(self.rows,dict(self.report,methods=bad),'fixture')
