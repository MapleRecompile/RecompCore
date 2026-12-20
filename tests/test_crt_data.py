import json
from pathlib import Path
import unittest
from tools.api_ledger import check_called_shape,classify
from tools.crt_data import attach


class DataLedger(unittest.TestCase):
    def setUp(self):
        source=Path(__file__).resolve().parents[1]/'docs/baselines/bf-import-parity.json'
        self.sites=json.loads(source.read_text())['crt_data']
        self.rows=[]
        for key,owners in self.sites.items():
            dll,name=key.split('!')
            decl=('i386 PE data export (non-executable section)' if dll=='msvcr71.dll'
                  else 'Wine 10 + MinGW i686 data export')
            self.rows.append(dict(project='ReBF2',dll=dll,api=name,owners=owners,
                                  declaration=decl,calls={},resolved={},absent={},status='unverified'))

    def test_slots(self):
        self.assertEqual(sum(map(len,self.sites.values())),22)
        attach(self.rows,self.sites)
        for row in self.rows:
            self.assertEqual(classify(row,{})[0],'partial')
            check_called_shape(row,partial=True)
            with self.assertRaises(ValueError):
                check_called_shape(dict(row,words=0),partial=True)

    def test_drift(self):
        for patch in [dict(owners=[]),dict(owners=['other']),dict(calls={'cold':1}),
                      dict(status='conflict'),dict(convention='cdecl'),dict(returns='int'),
                      dict(duplicate=True),dict(declaration='function'),dict(words=0)]:
            with self.assertRaises(ValueError):
                attach([dict(row,**patch) for row in self.rows],self.sites)
        with self.assertRaises(ValueError):
            attach([],self.sites)
        with self.assertRaises(ValueError):
            attach(self.rows,{})

    def test_locale_callers(self):
        from tools.api_ledger import check_crt_locale
        shape={'__crtCompareStringA':[7,1],'__crtCompareStringW':[7,1],
               '__crtLCMapStringA':[8,4],'__crtLCMapStringW':[7,4],'__crtGetStringTypeW':[6,2]}
        rows=[dict(project='ReBF2',dll='msvcr71.dll',api=name,words=n,argument_bits=[32]*n,
                   convention='cdecl',owners=['msvcp71.dll']) for name,(n,_) in shape.items()]
        check_crt_locale(rows,shape)
        for bad in ([7,4],[8,3]):
            with self.assertRaises(ValueError):
                check_crt_locale(rows,dict(shape,__crtLCMapStringA=bad))
        with self.assertRaises(ValueError):
            check_crt_locale(rows[:-1],shape)
