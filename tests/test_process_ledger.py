import unittest
from tools.api_ledger import RESOURCE_BINDINGS,attach_resource_contracts,PROCESS_BINDINGS,attach_process_contracts,classify
from recompcore.registry import annotate_maple_isolated


class ProcessLedger(unittest.TestCase):
    def rows(self,bindings=PROCESS_BINDINGS):
        return [dict(project='ReMaple',dll='user32.dll' if api.startswith('MessageBox') else 'kernel32.dll',
                     api=api,words=n,convention='stdcall',calls={},resolved={},absent={},
                     status='stub' if api in ('OpenProcess','SetConsoleCtrlHandler','TerminateThread','FatalAppExitA') else 'unverified',
                     project_bindings=[dict(handler=h,arguments=str(n),source='runtime/startup.cpp')])
                for api,(h,n,_) in bindings.items()]

    def test_reviewed_overrides(self):
        rows=self.rows()
        attach_process_contracts(rows)
        for row in rows:
            self.assertEqual(classify(row,{})[0],'partial')
            annotate_maple_isolated(row,partial=True)
            self.assertEqual(row['thread'],'guest')
            self.assertFalse(row['calls'])
            self.assertIn('guest_process.hpp',row['process_location'])

    def test_completion_wait(self):
        rows=self.rows()
        attach_process_contracts(rows)
        ports={}
        for row in rows:
            if 'Completion' in row['api']:
                annotate_maple_isolated(row,partial=True)
                ports[row['api']]=(row['words'],row['blocking'],row['error'])
        self.assertEqual(ports,{'CreateIoCompletionPort':(4,False,'NULL'),
                                'PostQueuedCompletionStatus':(4,False,'FALSE'),
                                'GetQueuedCompletionStatus':(5,True,'FALSE')})

    def test_binding_drift(self):
        for patch in (dict(words=1),dict(status='conflict'),dict(duplicate=True),
                      dict(project_bindings=[]),dict(opt_in='experimental'),dict(convention='cdecl')):
            rows=self.rows()
            rows[0].update(patch)
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                attach_process_contracts(rows)
        with self.assertRaises(ValueError):
            attach_process_contracts(self.rows()[:-1])

    def test_resource_evidence(self):
        rows=self.rows(RESOURCE_BINDINGS)
        with self.assertRaises(ValueError):
            attach_resource_contracts(rows,{})
        attach_resource_contracts(rows,{'resources'})
        for row in rows:
            self.assertEqual(classify(row,{})[0],'partial')
            self.assertIn('pe_resources.hpp',row['resource_location'])
        for patch in (dict(words=0),dict(duplicate=True),dict(project_bindings=[]),
                      dict(convention='cdecl'),dict(abi_only=True)):
            rows=self.rows(RESOURCE_BINDINGS)
            rows[0].update(patch)
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                attach_resource_contracts(rows,{'resources'})
