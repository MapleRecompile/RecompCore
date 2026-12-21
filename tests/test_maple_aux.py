import json
from pathlib import Path
import unittest

from tools import guest_exports,guest_stack,maple_aux
from tools.api_ledger import check_called_shape,checked_blocking,classify


class AuxiliaryExports(unittest.TestCase):
    def setUp(self):
        self.report=json.loads((Path(__file__).resolve().parents[1]/'docs/baselines/maple-aux.json').read_text())
        tables={dll:dict.fromkeys(names,1) for dll,(_,names) in maple_aux.CONFIG.items()}
        self.rows=[dict(project='ReMaple',dll=dll,api=api,owners=['MapleStory.exe'],calls={},
                        absent={},resolved={},status='unverified') for dll,t in tables.items() for api in t]
        guest_exports.annotate(self.rows,{'ReMaple':tables})
        for row in self.rows:
            n=maple_aux.CASES[row['api']][0]
            guest_stack.attach(row,dict(pop=4*n if row['dll']==maple_aux.IJ else 0,caller_words=n,
                                        ebp_reads=list(range(8,8+n*4,4)),entry='558bec'))

    def test_abi(self):
        maple_aux.attach(self.rows,self.report)
        self.assertEqual(len(self.rows),12)
        for row in self.rows:
            check_called_shape(row,partial=True)
            self.assertEqual(classify(row,{})[0],'partial')
            blocking=checked_blocking(row,partial=True)
            self.assertEqual(isinstance(blocking,str),row['api'] in maple_aux.CALLBACKS)
            self.assertEqual(bool(blocking),row['dll']==maple_aux.NM)
            self.assertFalse(row['calls'])

    def test_drift(self):
        for change in (dict(words=3),dict(guest_export='wrong'),dict(owners=[]),dict(calls={'scene':1}),
                       dict(project_bindings=[{}]),dict(status='conflict'),dict(declaration='suffix only')):
            self.setUp()
            self.rows[0].update(change)
            with self.assertRaises(ValueError):
                maple_aux.attach(self.rows,self.report)

    def test_incomplete(self):
        with self.assertRaises(ValueError):
            maple_aux.attach(self.rows[:-1],self.report)
        self.setUp()
        self.report['results']['ijlInit']['calls']-=1
        with self.assertRaises(ValueError):
            maple_aux.attach(self.rows,self.report)

    def test_dynamic_dispatch(self):
        row=dict(project='ReMaple',dll=maple_aux.NEW,api=maple_aux.DISPATCH,owners=[],calls={},
                 absent={},resolved={'chrome-offline':1},status='unverified')
        guest_exports.annotate([row],{'ReMaple':{maple_aux.NEW:{maple_aux.DISPATCH:1}}})
        frame=dict(pop=0,ebp_reads=[8,12,16,20],entry='558bec')
        with self.assertRaises(ValueError):
            guest_stack.attach(row,dict(frame,ebp_reads=[8,12,16]))
        guest_stack.attach(row,frame)
        for change in (dict(words=3),dict(resolved={}),dict(calls={'scene':1}),dict(owners=['MapleStory.exe'])):
            with self.assertRaises(ValueError):
                maple_aux.attach_dispatch([dict(row,**change)],self.report)
        maple_aux.attach_dispatch([row],self.report)
        check_called_shape(row,partial=True)
        self.assertEqual(classify(row,{})[0],'partial')
        self.assertTrue(checked_blocking(row,partial=True))
        self.assertFalse(row['calls'])
