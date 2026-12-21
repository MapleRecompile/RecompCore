import unittest

from recompcore.registry import annotate_maple_isolated
from tools.api_ledger import POLICY_SCOPE,attach_policy,checked_blocking,classify


class GuestPolicy(unittest.TestCase):
    def setUp(self):
        self.evidence={'policy':True,'registration':True}
        self.rows=[]
        items=[(dll,api,'guest_policy::'+name,n,'runtime/startup.cpp')
               for dll,scope in POLICY_SCOPE.items() for api,(name,n,_) in scope.items()]
        items.append(('kernel32.dll','FormatMessageA','format_message',7,'runtime/guest-dialog.cpp'))
        self.startups=dict.fromkeys(('chrome-offline','audio-cold','audio-warm','fourth-job-cold','fourth-job-warm'),1)
        for dll,api,handler,n,source in items:
            calls=self.startups.copy() if api in ('LookupPrivilegeValueA','AdjustTokenPrivileges') else {}
            self.rows.append(dict(project='ReMaple',dll=dll,api=api,words=n,argument_bits=[32]*n,
                convention='stdcall',returns='DWORD',status='unverified',calls=calls,resolved={},absent={},
                project_bindings=[dict(source=source,arguments=str(n),handler=handler)]))

    def test_scope(self):
        self.assertEqual(len(self.rows),22)
        attach_policy(self.rows,self.evidence)
        for row in self.rows:
            self.assertEqual(classify(row,{})[0],'partial')
            annotate_maple_isolated(row,partial=True)
            wait=checked_blocking(row,partial=True)
            self.assertEqual(wait,'callback: locale enumerator' if row['api']=='EnumSystemLocalesA' else False)
            self.assertTrue(row['scope'] and row['error'])

    def test_reject_changes(self):
        for patch in [dict(words=99),dict(argument_bits=[64]),dict(duplicate=True),dict(calls={'x':1}),
                      dict(status='conflict'),dict(project_bindings=[]),dict(abi_only=True)]:
            self.setUp()
            self.rows[0].update(patch)
            with self.assertRaises(ValueError):
                attach_policy(self.rows,self.evidence)

    def test_privilege_startups(self):
        for api in ('LookupPrivilegeValueA','AdjustTokenPrivileges'):
            for count in (0,2):
                self.setUp()
                calls=next(row['calls'] for row in self.rows if row['api']==api)
                if count:
                    calls['audio-cold']=count
                else:
                    del calls['audio-cold']
                with self.assertRaisesRegex(ValueError,api):
                    attach_policy(self.rows,self.evidence)

    def test_require_both_suites(self):
        for name in self.evidence:
            with self.assertRaises(ValueError):
                attach_policy(self.rows,{name:True})
        with self.assertRaises(ValueError):
            attach_policy(self.rows[:-1],self.evidence)
