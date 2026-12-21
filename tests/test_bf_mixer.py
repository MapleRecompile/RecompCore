import json
import unittest
from tools.api_ledger import attach_playback_mixer
from tools.compare_dispatch import BASE, MIXER_REFERENCE, MIXER_REPORT, SUITES, compare, digest


class MixerEvidence(unittest.TestCase):
    def setUp(self):
        self.data=json.loads((BASE/'bf-import-parity.json').read_text())
        self.rows=[]
        for key,n in self.data['mixer']['words'].items():
            dll,api=key.split('!')
            row=dict(project='ReBF2',dll=dll,api=api,convention='stdcall',words=n,
                     argument_bits=[32]*n,candidate='web/boot.mjs')
            prior='abi_only' if api=='mixerClose' else 'isolated'
            row[prior]=f"system_dispatch.mjs ({self.data['system']['counts'][key]})"
            self.rows.append(row)

    def test_pair(self):
        pair=json.loads((BASE/'bf-dispatch-mixer.json').read_text())
        self.assertEqual((pair['reference'],pair['report']),(MIXER_REFERENCE,MIXER_REPORT))
        cases={suite:self.data[suite] for suite in SUITES}
        self.assertEqual(digest(json.dumps(cases,sort_keys=True).encode()),MIXER_REPORT)
        self.assertEqual(compare(cases,cases,pair['wasm']),pair['suites'])

    def test_mixer(self):
        attach_playback_mixer(self.rows,self.data)
        self.assertEqual(len(self.rows),7)
        for row in self.rows:
            self.assertIn('mixer_dispatch.mjs',row['isolated'])
            self.assertNotIn('abi_only',row)

    def test_drift(self):
        for field in ('words','counts'):
            self.setUp()
            self.data['mixer'][field]['winmm.dll!mixerClose']-=1
            with self.assertRaises(ValueError):
                attach_playback_mixer(self.rows,self.data)
        self.setUp()
        with self.assertRaises(ValueError):
            attach_playback_mixer(self.rows[:-1],self.data)
        self.setUp()
        self.data['mixer']['wasm']='wrong'
        with self.assertRaises(ValueError):
            attach_playback_mixer(self.rows,self.data)
