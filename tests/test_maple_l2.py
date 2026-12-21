from copy import deepcopy
import csv
from io import StringIO
import unittest
from tools.maple_l2 import Observer
from tools.maple_l2_evidence import ROOT, EXPECTED, TRANSFER, matrix, validate, read


class MapleL2(unittest.TestCase):
    def setUp(self):
        self.world=read('maple-l2-world')
        self.controlled=read('maple-l2')
        self.contracts=read('maple-contracts')

    def test_inventory(self):
        out=StringIO()
        plan=ROOT/'docs/plan'
        matrix((plan/'paired-coverage.csv').read_text(),out)
        rows=list(csv.DictReader(StringIO(out.getvalue())))
        self.assertEqual({(r['api'],r['variant']) for r in rows},
                         {(k,s) for k in EXPECTED for s in ('control','current')})
        self.assertEqual(len(rows),32)
        self.assertEqual(len(TRANSFER),4)
        for row in rows:
            self.assertEqual(row['returned']=='0',row['api'] in TRANSFER)
            self.assertGreater(int(row['entered']),0)
            self.assertEqual(int(row['invalid']),0,row)

    def test_missing_or_changed(self):
        for case in ('trace','transfer','status','pending','route','count','suite','inputs','missing','invalid','layout','cursor'):
            w=deepcopy(self.world)
            c=deepcopy(self.controlled)
            r=w['scenes']['audio-cold']['current']
            if case=='trace':r['trace']=''
            if case=='transfer':r['apis']['ExitProcess']=[1,1,1,0,0,0,0,0]
            if case=='status':c['interfaces']['ExitThread']['kind']='controlled'
            if case=='pending':r['apis']['WaitForSingleObject'][0]-=1
            if case=='route':del w['scenes']['fourth-job-warm']
            if case=='count':r['apis']['recv'][2]+=1
            if case=='suite':c['interfaces']['Sleep']['cases']=True
            if case=='inputs':w['inputs'].clear()
            if case=='invalid':
                r['apis']['recv'][2]-=1
                r['apis']['recv'][3]+=1
            if case=='layout':r['apis']['GetObjectA'][7]^=1
            if case=='cursor':r['apis']['IDirectSoundBuffer::GetCurrentPosition'][7]=0
            if case=='missing':del r['apis']['GetKeyState']
            with self.subTest(case=case),self.assertRaises(ValueError):
                validate(w,c,self.contracts)

    def test_divergence(self):
        observer=Observer()
        observer.record('network','./native',b'L2 recv 2 0 17\n')
        with self.assertRaisesRegex(ValueError,'native/Wasm'):
            observer.record('network','node',b'L2 recv 2 0 18\n')
