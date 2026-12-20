import json
from pathlib import Path
import unittest

from tools import guest_exports,maple_filters
from tools.api_ledger import check_called_shape,checked_blocking,classify


class FilterExports(unittest.TestCase):
    def setUp(self):
        self.report=json.loads((Path(__file__).resolve().parents[1]/'docs/baselines/maple-filters.json').read_text())
        dll=maple_filters.DLL.lower()
        self.rows=[dict(project='ReMaple',dll=dll,api=api,owners=['Canvas.dll'],calls={},absent={},resolved={},
                        status='unverified') for api in maple_filters.NAMES]
        guest_exports.annotate(self.rows,{'ReMaple':{dll:dict.fromkeys(maple_filters.NAMES,1)}})
        for row in self.rows:
            n=1 if 'Close' in row['api'] else 3
            row.update(words=n,convention='cdecl',argument_bits=[32]*n,
                       returns='void' if n==1 else 'struct ZIStream *',declaration=f'llvm-undname i686 cdecl/{n}')

    def test_abi(self):
        maple_filters.attach(self.rows,self.report)
        for row in self.rows:
            check_called_shape(row,partial=True)
            self.assertTrue(checked_blocking(row,partial=True))
            self.assertEqual(classify(row,{})[0],'partial')
            self.assertFalse(row['calls'])

    def test_drift(self):
        for change in (dict(returns='void'),dict(owners=[]),dict(convention='stdcall'),dict(guest_export='wrong'),
                       dict(project_bindings=[{}]),dict(calls={'scene':1}),dict(status='conflict')):
            self.setUp()
            self.rows[0].update(change)
            with self.assertRaises(ValueError):
                maple_filters.attach(self.rows,self.report)

    def test_missing_close(self):
        with self.assertRaises(ValueError):
            maple_filters.attach(self.rows[:-1],self.report)
        self.setUp()
        self.report['results']['close_filter']['calls']-=1
        with self.assertRaises(ValueError):
            maple_filters.attach(self.rows,self.report)
