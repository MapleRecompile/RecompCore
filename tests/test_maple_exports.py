import json
from pathlib import Path
import unittest

from tools.api_ledger import checked_blocking,check_called_shape,classify
from tools.guest_exports import annotate
from tools.maple_exports import attach,MODULES,NAMES,PCOM


class TranslatedExports(unittest.TestCase):
    def setUp(self):
        self.report=json.loads((Path(__file__).resolve().parents[1]/'docs/baselines/maple-exports.json').read_text())
        tables={dll:dict.fromkeys(NAMES,1) for dll in MODULES}
        tables['pcom.dll'].update(dict.fromkeys(PCOM,1))
        self.rows=[dict(project='ReMaple',dll=dll,api=api,owners=[],calls={},absent={},resolved={'scene':1},
                        status='unverified') for dll,entries in tables.items() for api in entries]
        annotate(self.rows,{'ReMaple':tables})
        for row in self.rows:
            if row['api'] in PCOM:
                row.update(convention='cdecl',declaration='i386 frame inputs + plain RET, arity unverified')

    def test_verified_shapes(self):
        attach(self.rows,self.report)
        self.assertEqual(len(self.rows),18)
        for row in self.rows:
            check_called_shape(row,partial=True)
            self.assertEqual(classify(row,{})[0],'partial')
            self.assertEqual(bool(checked_blocking(row,partial=True)),row['api'] in ('DllGetClassObject','PcRootNameSpace'))
            self.assertFalse(row['calls'])
            if row['api'] in PCOM:
                self.assertEqual(row['words'],PCOM[row['api']][3])

    def test_drift(self):
        for change in (dict(words=9),dict(guest_export='wrong'),dict(candidate='host'),dict(resolved={}),
                       dict(project_bindings=[{}]),dict(calls={'scene':1}),dict(status='conflict')):
            self.setUp()
            self.rows[0].update(change)
            with self.assertRaises(ValueError):
                attach(self.rows,self.report)

    def test_missing_evidence(self):
        with self.assertRaises(ValueError):
            attach(self.rows[:-1],self.report)
        self.setUp()
        self.report['results']['Canvas.dll']['queries']=1
        with self.assertRaises(ValueError):
            attach(self.rows,self.report)
