import unittest
from tools.api_ledger import LEGACY_FILES, attach_legacy_files


class LegacyFiles(unittest.TestCase):
    def setUp(self):
        self.rows=[]
        for api,(dll,n,handler,_) in LEGACY_FILES.items():
            row=dict(project='ReMaple',dll=dll,api=api,convention='stdcall',words=n,
                     argument_bits=[32]*n,isolated='io::'+handler,scope='test')
            if api=='GetPrivateProfileStringW':
                row['implementation']='kernel32_wide.cpp::'+handler
            else:
                row['project_bindings']=[dict(handler=handler,source='runtime/startup.cpp',arguments=str(n))]
            self.rows.append(row)

    def test_routes(self):
        attach_legacy_files(self.rows)
        index={row['api']:row for row in self.rows}
        self.assertEqual(len(index),17)
        self.assertTrue(index['OpenFile']['blocking'])
        self.assertFalse(index['UrlEscapeW']['blocking'])
        self.assertIn('kernel32_wide.cpp',index['GetPrivateProfileStringW']['file_location'])

    def test_drift(self):
        for change in (dict(duplicate=True),dict(convention='cdecl'),dict(abi_only='kit'),
                       dict(argument_bits=[32]),dict(project_bindings=[]),dict(isolated='io::wrong')):
            with self.subTest(change=change),self.assertRaises(ValueError):
                attach_legacy_files([dict(self.rows[0],**change),*self.rows[1:]])
        with self.assertRaises(ValueError):
            attach_legacy_files(self.rows[:-1])
        with self.assertRaises(ValueError):
            attach_legacy_files(self.rows+self.rows[:1])
