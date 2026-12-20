import unittest
from tools.api_ledger import WAIT_SCOPE, attach_wait_contracts


class WaitLedger(unittest.TestCase):
    def rows(self):
        rows=[]
        for api,(words,_) in WAIT_SCOPE.items():
            source='kernel32_wide.cpp' if api=='CreateEventW' else 'kernel32.cpp'
            row=dict(project='ReMaple',dll='kernel32.dll',api=api,words=words,
                     convention='stdcall',implementation=source+'::k_'+api)
            if api=='OpenEventW':
                del row['implementation']
            if api=='OpenMutexA':
                del row['implementation']
                row['project_bindings']=[dict(source='runtime/startup.cpp',handler='open_mutex_ansi')]
            rows.append(row)
        return rows

    def test_wait_bindings(self):
        rows=self.rows()
        other=dict(rows[0],project='ReBF2')
        attach_wait_contracts([other,*rows])
        self.assertNotIn('isolated',other)
        self.assertTrue(all(row['isolated'].startswith('wait::') for row in rows))
        self.assertTrue(all(row['scope'].startswith('Fresh Core Wasm only.') for row in rows))

    def test_drift(self):
        for change in (dict(words=0),dict(duplicate=True),dict(convention='cdecl'),
                       dict(status='conflict'),dict(implementation='unknown')):
            rows=self.rows()
            rows[0].update(change)
            with self.assertRaises(ValueError):
                attach_wait_contracts(rows)
        rows=self.rows()
        with self.assertRaises(ValueError):
            attach_wait_contracts(rows[:-1])
        rows=self.rows()
        binding=next(row['project_bindings'][0] for row in rows if row['api']=='OpenMutexA')
        binding['handler']='unverified'
        with self.assertRaises(ValueError):
            attach_wait_contracts(rows)


    def test_generated_entries(self):
        rows=self.rows()
        lookup={r['api']:r for r in rows}
        lookup['GetExitCodeThread']['abi_only']='io::k_GetExitCodeThread'
        attach_wait_contracts(rows)
        self.assertNotIn('abi_only',lookup['GetExitCodeThread'])
        self.assertTrue(lookup['GetExitCodeThread']['blocking'])
        lookup['OpenEventW']['implementation']='kernel32.cpp::other'
        with self.assertRaisesRegex(ValueError,'OpenEventW'):
            attach_wait_contracts(rows)


class HeapLedger(unittest.TestCase):
    def test_bindings(self):
        from tools.api_ledger import HEAP_SCOPE,attach_heap_contracts
        rows=[dict(project='ReMaple',dll='kernel32.dll',api=name,words=words,
                   convention='stdcall',implementation='kernel32.cpp::k_'+name)
              for name,(words,_) in HEAP_SCOPE.items()]
        other=dict(rows[1],project='ReBF2')
        attach_heap_contracts([other,*rows])
        self.assertNotIn('isolated',other)
        self.assertEqual(len(rows),7)
        for row in rows:
            self.assertEqual(row['isolated'],'heap::k_'+row['api'])
            self.assertEqual('heap_location' in row,row['api']!='GetProcessHeap')
        for change in (dict(status='stub'),dict(implementation='other'),dict(words=5),
                       dict(convention='cdecl'),dict(project_bindings=[{}])):
            with self.assertRaises(ValueError):
                attach_heap_contracts([dict(rows[0],**change),*rows[1:]])
        for invalid in (rows[:-1],rows+rows):
            with self.assertRaises(ValueError):
                attach_heap_contracts(invalid)
