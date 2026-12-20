import json
import unittest
from unittest.mock import patch

from tools.bf_guest_calls import BASELINE,HIDDEN,attach,collect


class GuestCalls(unittest.TestCase):
    def setUp(self):
        self.report=json.loads(BASELINE.read_text())
        self.fixture={'wasm':self.report['d3dx']['wasm'],'import_kinds':{}}
        self.tables={}
        self.rows={}
        for suite in ('msvcp','d3dx','memory'):
            result=self.report[suite]
            dll=result['dll']
            self.fixture['import_kinds'][dll]={'data':[],'forwarded':[]}
            self.tables[dll]={}
            for api,e in result['entries'].items():
                self.tables[dll][api]=e['rva']
                words=HIDDEN.get(api,e['words'])
                self.rows[api]=dict(project='ReBF2',dll=dll,api=api,owners=e['owners'][:],
                                    guest_export='guest export '+dll+'!'+api,words=words,
                                    argument_bits=[32]*words,convention=e['cc'],returns='this',calls={})

    def apply_report(self):
        attach(self.rows.values(),self.report,self.tables,self.fixture)

    def test_actual_stack(self):
        self.apply_report()
        self.assertEqual(len(self.rows),186)
        for api,row in self.rows.items():
            self.assertTrue(row['isolated'] and row['scope'] and not row['calls'])
            if api in HIDDEN:
                self.assertEqual(row['argument_bits'],[32]*(HIDDEN[api]+1))
                self.assertEqual(row['words'],HIDDEN[api]+1)

    def test_reject_drift(self):
        api='D3DXCreateBuffer'
        for field,value in [('rva',0),('cc','cdecl'),('owners',[]),('words',1),('calls',0)]:
            with self.subTest(field=field):
                self.setUp()
                self.report['d3dx']['entries'][api][field]=value
                with self.assertRaises(ValueError):
                    self.apply_report()

    def test_reject_wrong_build(self):
        self.fixture['wasm']='0'*64
        with self.assertRaises(ValueError):
            self.apply_report()

    def test_reject_double_count(self):
        self.rows['D3DXComputeBoundingBox']['calls']['node-startup']=1
        with self.assertRaises(ValueError):
            self.apply_report()

    def test_reject_hidden_argument_drift(self):
        self.rows[next(iter(HIDDEN))]['returns']='void'
        with self.assertRaises(ValueError):
            self.apply_report()

    def test_reject_divergent_execution(self):
        with patch('subprocess.check_output',side_effect=[b'{}',b'{"calls":1}']):
            with self.assertRaisesRegex(ValueError,'divergent'):
                collect(None)
