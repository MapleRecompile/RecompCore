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

    def test_frozen_mapping_inputs(self):
        from tools.compare_dispatch import verify_reference,digest
        vectors=(BASE.parents[1]/'tests/mapping_cases.json').read_bytes()
        expected=digest(json.dumps(self.sample,sort_keys=True).encode())
        verify_reference(self.sample,vectors,expected)
        with self.assertRaisesRegex(ValueError,'mapping cases'):
            verify_reference(self.sample,b'[]',expected)
        self.sample['winsock']['trace']='b'*64
        with self.assertRaisesRegex(ValueError,'frozen dispatch'):
            verify_reference(self.sample,vectors,expected)

    def test_archived_dispatch_pair(self):
        from tools.compare_dispatch import REFERENCE, REFERENCE_REPORT, digest
        pair=json.loads((BASE/'bf-dispatch-diagnostics.json').read_text())
        self.assertEqual(pair['reference'],REFERENCE)
        self.assertEqual(pair['report'],REFERENCE_REPORT)
        self.assertEqual(pair['mapping_vectors'],digest((BASE.parents[1]/'tests/mapping_cases.json').read_bytes()))
        self.assertEqual(set(pair['suites']),set(SUITES))
        self.assertEqual(sum(row['calls'] for row in pair['suites'].values()),3103)
