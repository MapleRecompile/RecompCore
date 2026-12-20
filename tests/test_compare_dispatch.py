from copy import deepcopy
import json
import unittest

from tools.compare_dispatch import BASE, SUITES, compare


class DispatchPair(unittest.TestCase):
    def setUp(self):
        data=json.loads((BASE/'bf-import-parity.json').read_text())
        self.wasm=data['wasm']
        self.sample={s:data[s] for s in SUITES}

    def test_totals(self):
        result=compare(self.sample,deepcopy(self.sample),self.wasm)
        for name,row in result.items():
            self.assertEqual(row['calls'],sum(self.sample[name]['counts'].values()))
            self.assertEqual(row['interfaces'],len(self.sample[name]['words']))

    def test_different_hosts(self):
        for patch in [dict(wasm='a'*64),dict(trace='b'*64),dict(words={}),dict(counts={})]:
            other=deepcopy(self.sample)
            other['crt'].update(patch)
            with self.assertRaisesRegex(ValueError,'dispatch mismatch crt'):
                compare(self.sample,other,self.wasm)
        with self.assertRaisesRegex(ValueError,'incomplete'):
            compare({},self.sample,self.wasm)

    def test_invalid_both_sides(self):
        for field,value in [('counts',True),('words',-1)]:
            other=deepcopy(self.sample)
            values=other['user'][field]
            values[next(iter(values))]=value
            with self.assertRaisesRegex(ValueError,'invalid dispatch evidence'):
                compare(other,other,self.wasm)
