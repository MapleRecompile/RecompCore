import unittest

from recompcore.registry import Contract
from tools.oman_returns import check_sample


class OmanReturns(unittest.TestCase):
    def setUp(self):
        self.contract=Contract('stdcall',2,'test')
        self.sample=dict(pops={'8':7},resumed={'8':2},redirected=2,fast=0)

    def test_resume(self):
        self.assertEqual(check_sample(self.sample,9,self.contract,{}),(7,2,0))
        for change in [dict(pops={'4':7}),dict(resumed={'0':2}),dict(redirected=0),
                       dict(pops={'8':6}),dict(pops={'8':True}),dict(switched=1),
                       dict(pops={'-4':7}),dict(pops={'8':0}),dict(resumed={})]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                check_sample(dict(self.sample,**change),9,self.contract,{})

    def test_wasm_binding(self):
        sample=dict(pops={},resumed={},redirected=0,fast=3,kind=42)
        self.assertEqual(check_sample(sample,3,self.contract,{42:8}),(0,0,3))
        for pops in [{},{42:4},{42:False}]:
            with self.assertRaises(ValueError):check_sample(sample,3,self.contract,pops)
        with self.assertRaises(ValueError):check_sample(sample,4,self.contract,{42:8})

    def test_caller_cleanup(self):
        row=dict(pops={'0':3},resumed={},redirected=0,fast=0)
        for cc,n in [('cdecl',None),('cdecl',2),('x87',0),('thiscall',0)]:
            self.assertEqual(check_sample(row,3,Contract(cc,n,'test'),{}),(3,0,0))
        with self.assertRaises(ValueError):check_sample(row,3,Contract('thiscall',1,'test'),{})

    def test_held_escape(self):
        import json
        from pathlib import Path
        from tools.oman_returns import check_join_input
        path=Path(__file__).resolve().parents[1]/'docs/baselines/bf-oman-join-two.json'
        data=json.loads(path.read_text())
        check_join_input(data)
        for change in [dict(join_frames=1),dict(sync_input=False),dict(input={})]:
            with self.assertRaises(ValueError):
                check_join_input(dict(data,**change))
        data['input']['cold']['keyboard']['dropped']+=1
        with self.assertRaises(ValueError):
            check_join_input(data)

    def test_browser_report(self):
        from pathlib import Path
        from tools.oman_returns import return_matrix
        import json,csv,io
        from unittest.mock import patch
        root=Path(__file__).resolve().parents[1]/'docs'
        base=json.loads((root/'baselines/bf-oman-api.json').read_text())
        data=json.loads((root/'baselines/bf-oman-stack.json').read_text())
        with (root/'plan/api-ledger.csv').open() as f:
            rows=[dict(r,words=int(r['stack_words']) if r['stack_words'] else None,
                       calls=dict.fromkeys(k.split('=')[0] for k in r['calls'].split('|')))
                  for r in csv.DictReader(f)]
        pops={k:4 if k in (13,14,15,16,32,33) else 0 for k in range(1,39)}
        pops.update({k:4*(k-40) for k in range(41,48)})
        def check():
            out=io.StringIO()
            with patch('tools.oman_returns.wasm_pops',return_value=pops):
                return_matrix(rows,base,data,None,out)
            return out.getvalue()
        self.assertEqual(len(check().splitlines()),1+len(data['calls']['cold']))
        warm=data['stacks']['warm']
        name='USER32.dll!DispatchMessageA'
        record=warm.pop(name)
        with self.assertRaises(ValueError):check()
        warm[name]=dict(record,resumed={})
        with self.assertRaises(ValueError):check()
        warm[name]=record
        next(v for v in warm.values() if v['fast'])['kind']=0
        with self.assertRaises(ValueError):check()
