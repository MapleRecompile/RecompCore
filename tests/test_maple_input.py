import unittest

from tools.api_ledger import INPUT_IME, INPUT_WINDOWS, attach_input_contracts, classify


class InputContracts(unittest.TestCase):
    def rows(self):
        result=[]
        for dll,entries in [('user32.dll',INPUT_WINDOWS),('imm32.dll',INPUT_IME)]:
            for api,fields in entries.items():
                if dll=='imm32.dll':
                    handler,n,_=fields
                    evidence=dict(test='tools/s8/input.test.cpp',suite='input',scope='fixture')
                    binding=dict(source='backends/input/ime.cpp',handler=handler,arguments=str(n),isolated=evidence)
                    data=dict(project_bindings=[binding])
                else:
                    n=fields[0]
                    data=dict(implementation='user32.cpp::u_'+api)
                result.append(dict(project='ReMaple',dll=dll,api=api,convention='stdcall',
                                   words=n,argument_bits=[32]*n,status='unverified',
                                   absent={},resolved={'cold':1},calls={},**data))
        return result

    def test_scope(self):
        rows=self.rows()
        attach_input_contracts(rows)
        for row in rows:
            self.assertEqual(classify(row,{})[0],'partial')
            if row['api']=='ImmGetCandidateListA':
                self.assertEqual(row['isolated'],'input::candidate_list')
                self.assertIn('empty candidate page',row['error'])
            self.assertFalse(row['calls'])

    def test_drift(self):
        with self.assertRaisesRegex(ValueError,'missing input'):
            attach_input_contracts(self.rows()[1:])
        for patch in [dict(convention='cdecl'),dict(duplicate=True),dict(words=0),
                      dict(argument_bits=[64]),dict(implementation='user32.cpp::u_GetFocus')]:
            rows=self.rows()
            rows[0].update(patch)
            with self.assertRaises(ValueError):
                attach_input_contracts(rows)
        for patch in [dict(handler='other'),dict(arguments='0'),dict(isolated={}),dict(source='elsewhere.cpp')]:
            rows=self.rows()
            rows[-1]['project_bindings'][0].update(patch)
            with self.assertRaisesRegex(ValueError,'changed IME'):
                attach_input_contracts(rows)
