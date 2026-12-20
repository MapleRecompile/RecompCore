import unittest
from tools.api_ledger import OLE_ROUTES, attach_ole_routes


class OleLedger(unittest.TestCase):
    def entries(self):
        for api,(handler,n,_,_) in OLE_ROUTES.items():
            source='runtime/startup.cpp' if handler.endswith('_sta') else 'runtime/clipboard.cpp'
            yield dict(project='ReMaple',dll='kernel32.dll' if api=='GlobalSize' else 'ole32.dll',
                       api=api,words=n,argument_bits=[32]*n,convention='stdcall',
                       project_bindings=[dict(handler=handler,arguments=str(n),source=source)])

    def test_routes(self):
        rows=list(self.entries())
        attach_ole_routes(rows)
        self.assertEqual(len(rows),9)
        self.assertEqual([r['api'] for r in rows if r['blocking'] is None],['OleRun'])
        self.assertTrue(all(r['isolated'].startswith('ole::') for r in rows))

    def test_drift(self):
        rows=list(self.entries())
        for change in [dict(project='ReBF2'),dict(argument_bits=[64]),dict(duplicate=True),
                       dict(convention='cdecl'),dict(project_bindings=[]),dict(status='conflict')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                attach_ole_routes(rows[:-1]+[dict(rows[-1],**change)])
        with self.assertRaises(ValueError):
            attach_ole_routes(rows+rows[:1])
