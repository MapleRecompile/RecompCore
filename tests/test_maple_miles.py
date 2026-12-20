import json
from pathlib import Path
import unittest

from tools import guest_exports,guest_stack,maple_miles
from tools.api_ledger import check_called_shape,checked_blocking,classify


class MilesExports(unittest.TestCase):
    def setUp(self):
        self.report=json.loads((Path(__file__).resolve().parents[1]/'docs/baselines/maple-miles.json').read_text())
        self.rows=[dict(project='ReMaple',dll='mss32.dll',api=api,owners=['MapleStory.exe'],calls={},
                        absent={},resolved={},status='unverified') for api in guest_stack.MILES]
        guest_exports.annotate(self.rows,{'ReMaple':{'mss32.dll':dict.fromkeys(guest_stack.MILES,1)}})
        for row in self.rows:
            guest_stack.attach(row,dict(pop=4*row['words'],sites=len(guest_stack.MILES[row['api']])))

    def test_isolated(self):
        maple_miles.attach(self.rows,self.report)
        self.assertEqual(len(self.rows),12)
        for row in self.rows:
            check_called_shape(row,partial=True)
            self.assertFalse(checked_blocking(row,partial=True))
            self.assertEqual(classify(row,{})[0],'partial')
            self.assertFalse(row['calls'])
            self.assertIn('simulated backend',row['scope'])

    def test_bindings(self):
        for change in (dict(words=3),dict(guest_export='wrong'),dict(owners=[]),dict(calls={'scene':1}),
                       dict(project_bindings=[{}]),dict(status='conflict'),dict(declaration='suffix only')):
            self.setUp()
            self.rows[0].update(change)
            with self.assertRaises(ValueError):
                maple_miles.attach(self.rows,self.report)

    def test_incomplete(self):
        with self.assertRaises(ValueError):
            maple_miles.attach(self.rows[:-1],self.report)
        self.setUp()
        self.report['results']['quick_play']['calls']-=1
        with self.assertRaises(ValueError):
            maple_miles.attach(self.rows,self.report)
