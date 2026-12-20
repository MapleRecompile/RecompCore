import unittest
from tools.api_ledger import PROCESS_BINDINGS,attach_process_contracts,classify
from recompcore.registry import annotate_maple_isolated


class ProcessLedger(unittest.TestCase):
    def rows(self):
        return [dict(project='ReMaple',dll='user32.dll' if api.startswith('MessageBox') else 'kernel32.dll',
                     api=api,words=n,convention='stdcall',calls={},resolved={},absent={},
                     status='stub' if api in ('OpenProcess','SetConsoleCtrlHandler','TerminateThread','FatalAppExitA') else 'unverified',
                     project_bindings=[dict(handler=h,arguments=str(n),source='runtime/startup.cpp')])
                for api,(h,n,_) in PROCESS_BINDINGS.items()]

    def test_reviewed_overrides(self):
        rows=self.rows()
        attach_process_contracts(rows)
        for row in rows:
            self.assertEqual(classify(row,{})[0],'partial')
            annotate_maple_isolated(row,partial=True)
            self.assertEqual(row['thread'],'guest')
            self.assertFalse(row['calls'])
            self.assertIn('guest_process.hpp',row['process_location'])

    def test_binding_drift(self):
        for patch in (dict(words=1),dict(status='conflict'),dict(duplicate=True),
                      dict(project_bindings=[]),dict(opt_in='experimental'),dict(convention='cdecl')):
            rows=self.rows()
            rows[0].update(patch)
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                attach_process_contracts(rows)
        with self.assertRaises(ValueError):
            attach_process_contracts(self.rows()[:-1])
