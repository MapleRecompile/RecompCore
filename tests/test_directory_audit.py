import hashlib
import json
from pathlib import Path
import unittest

from tools.directory_audit import API, REFERENCE, compare, restore_resolver


class DirectoryAudit(unittest.TestCase):
    def test_frozen_delta(self):
        base=Path(__file__).resolve().parents[1]/'docs/baselines'
        def load(name):
            return json.loads((base/(name+'.json')).read_text())
        delta=load('bf-directory-delta')
        self.assertEqual(delta['reference'],REFERENCE)
        self.assertEqual(delta['calls'],delta['control_matches'])
        for label,name in [('legacy_trace','bf-stack-bf65766'),('current_trace','bf-stack')]:
            baseline=load(name)
            self.assertEqual(delta[label],baseline['trace'])
            self.assertEqual(delta['wasm'],baseline['wasm'])
            self.assertEqual(delta['calls'],sum(baseline['checked'].values())+sum(baseline['resumed'].values()))
        changes=delta['differences']
        self.assertEqual([d['form'] for d in changes],['empty','root']+['extended']*5)
        self.assertEqual([d['index'] for d in changes],[85187,85188,85190,85191,85192,85193,85194])
        self.assertEqual(changes[1]['before'][1:],changes[1]['after'][1:])
        self.assertEqual(changes[0]['after'][-1],changes[1]['after'][0])
        for d in changes[:1]+changes[2:]:
            self.assertEqual(d['before'][1],1)
            self.assertEqual(d['after'][1:],[0,183])

    def test_unrelated_change(self):
        def baseline(rows):
            raw=json.dumps([r[:2] for r in rows],separators=(',',':')).encode()
            return dict(wasm='a'*64,trace=hashlib.sha256(raw).hexdigest())
        before=[[API,'a',['empty',2,1,2]]]
        after=[[API,'b',['empty',2,0,183]]]
        def run(current,control):
            return compare(before,current,control,baseline(before),baseline(current))
        self.assertEqual(run(after,before)['control_matches'],1)
        for current,control in [(after,after),([],before),(before,before),
                                ([['Other','b',after[0][2]]],before),
                                ([[API,'b',before[0][2]]],before)]:
            with self.assertRaises(ValueError):
                run(current,control)

    def test_scope(self):
        target="            const p=norm(s.endsWith('W')?wideStr(a):str(a))"
        legacy='    const norm=p=>p'
        self.assertIn("s==='CreateDirectoryW'?legacyNorm:norm",restore_resolver(legacy,target))
        for source in ('',target+target):
            with self.assertRaises(ValueError):
                restore_resolver(legacy,source)
