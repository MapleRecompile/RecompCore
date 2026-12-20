import unittest

from recompcore.registry import annotate_maple_isolated
from tools.api_ledger import INTERNET_SCOPE,attach_internet,checked_blocking,classify


class InternetLedger(unittest.TestCase):
    def rows(self):
        return [dict(project='ReMaple',dll='wininet.dll',api=name,owners=['owner'],calls={},absent={},resolved={},
                     convention='stdcall',argument_bits=[32]*n,words=n,returns='WINBOOL',status='unverified',
                     project_bindings=[dict(source='runtime/startup.cpp',arguments=str(n),handler='offline_internet::'+name)])
                for name,(n,_) in INTERNET_SCOPE.items()]

    def test_inventory(self):
        rows=self.rows()
        self.assertEqual(len(rows),24)
        attach_internet(rows,{'internet':True})
        for row in rows:
            self.assertEqual(classify(row,{})[0],'partial')
            annotate_maple_isolated(row,partial=True)
            self.assertFalse(checked_blocking(row,partial=True))
            self.assertIn('Offline',row['scope'])
            self.assertIn('offline_internet.hpp',row['socket_location'])

    def test_missing_or_ambiguous(self):
        with self.assertRaises(ValueError):
            attach_internet(self.rows(),{})
        with self.assertRaises(ValueError):
            attach_internet(self.rows()[1:],{'internet':True})
        for change in (dict(owners=[]),dict(argument_bits=[]),dict(convention='cdecl'),dict(words=0),
                       dict(project_bindings=[]),dict(duplicate=True),dict(status='conflict'),dict(calls={'scene':1})):
            with self.subTest(change=change):
                rows=self.rows()
                rows[0].update(change)
                with self.assertRaises(ValueError):
                    attach_internet(rows,{'internet':True})
