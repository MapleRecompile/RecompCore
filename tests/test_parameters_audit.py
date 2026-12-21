import json
from pathlib import Path
import unittest
from tools.parameters_audit import verify


class DesktopAudit(unittest.TestCase):
    def setUp(self):
        folder=Path(__file__).resolve().parents[1]/'docs/baselines'
        self.frozen=json.loads((folder/'bf-stack.json').read_text())
        self.data=json.loads((folder/'bf-parameters.json').read_text())

    def test_reference(self):
        verify(self.data,self.frozen)

    def test_oman(self):
        from tools.game_calls import compare_rounds,validate_route_checks
        folder=Path(__file__).resolve().parents[1]/'docs/baselines'
        reference=json.loads((folder/'bf-oman-stack.json').read_text())
        candidate=json.loads((folder/'bf-oman-parameters.json').read_text())
        compare_rounds(reference,candidate)
        validate_route_checks(candidate['routeChecks'])
        for mode in ('cold','warm'):
            key,=[n for n in candidate['calls'][mode] if n.endswith('!SystemParametersInfoA')]
            self.assertEqual(candidate['calls'][mode][key],len(self.data['actions']))
            row=candidate['stacks'][mode][key]
            self.assertEqual(row['pops'],{'16':9})
            self.assertEqual(row['redirected'],0)

    def test_flags(self):
        self.data['actions'][0]['after']['fields'][1]=0
        with self.assertRaises(ValueError):
            verify(self.data,self.frozen)

    def test_other_registers(self):
        fields=self.data['fields']
        fields['ebx_out']=fields.pop('eax_in')
        with self.assertRaises(ValueError):
            verify(self.data,self.frozen)
