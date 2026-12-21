import json
from pathlib import Path
import unittest

from tools.input_evidence import join_report,join_translation

BASE=Path(__file__).resolve().parents[1]/'docs/baselines'


class JoinTranslation(unittest.TestCase):
    def test_trace_order(self):
        # The release and the first read can have the same frame number.
        data=json.loads((BASE/'bf-oman-gdi.json').read_text())
        for mode,held in [('cold',False),('warm',True)]:
            sample=data['input'][mode]
            row=join_translation(sample,data['calls'][mode])
            self.assertEqual((row['held'],row['translated']),(held,held))
        self.assertEqual(row['up'],row['read'])

    def test_partial_translation(self):
        data=json.loads((BASE/'bf-oman-input.json').read_text())
        sample=data['input']['cold']
        counts=data['calls']['cold']
        sample['trace']=[x for x in sample['trace'] if x[1]!='ToAsciiEx']
        counts.pop('USER32.dll!ToAsciiEx')
        with self.assertRaisesRegex(ValueError,'unrelated character'):
            join_translation(sample,counts)

    def test_queue_loss(self):
        data=json.loads((BASE/'bf-oman-input-sync.json').read_text())
        sample=data['input']['warm']
        sample['keyboard']['queued']+=1
        with self.assertRaisesRegex(ValueError,'incomplete keyboard'):
            join_translation(sample,data['calls']['warm'])

    def test_archived_join_trials(self):
        trials=join_report(BASE)
        self.assertEqual(len(trials),18)
        self.assertEqual(sum(row['translated'] for row in trials.values()),11)
        for mode in ('cold','warm'):
            control=trials['input-sync/'+mode]
            extended=trials['join-two/'+mode]
            self.assertTrue(control['sync'] and extended['sync'])
            self.assertFalse(control['translated'])
            self.assertTrue(extended['translated'])
            self.assertEqual(extended['down'],control['down'])
            self.assertEqual(extended['up'],control['up']+1)
            self.assertLess(extended['read'],extended['up'])
