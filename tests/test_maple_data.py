import unittest

from tools.api_ledger import check_called_shape,classify
from tools.maple_data import attach,SLOTS,valid


class CRTDataImports(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(project='ReMaple',dll=dll,api=key,owners=['test.dll'],calls={},absent={},
                        resolved={},status='unverified',declaration='Wine 10 + MinGW i686 data export')
                   for dll,key in SLOTS]

    def test_data_not_calls(self):
        attach(self.rows,{'slots':True})
        self.assertEqual(len(self.rows),3)
        for row in self.rows:
            self.assertTrue(valid(row))
            self.assertEqual(classify(row,{})[0],'partial')
            check_called_shape(row,partial=True)
            with self.assertRaises(ValueError):
                check_called_shape(dict(row,words=0),partial=True)

    def test_drift(self):
        for change in (dict(owners=[]),dict(convention='cdecl'),dict(returns='void'),dict(calls={'scene':1}),
                       dict(project_bindings=[{}]),dict(duplicate=True),dict(declaration='unverified')):
            self.setUp()
            self.rows[0].update(change)
            with self.assertRaises(ValueError):
                attach(self.rows,{'slots':True})

    def test_incomplete(self):
        with self.assertRaises(ValueError):
            attach(self.rows,{})
        with self.assertRaises(ValueError):
            attach(self.rows[:-1],{'slots':True})
