import unittest
from tools.api_ledger import attach_vm_contracts, attach_environment_contracts


class VmLedger(unittest.TestCase):
    def rows(self):
        return [dict(project=p,dll='kernel32.dll',api=a,convention='stdcall',
                     isolated='fixture',scope='test',words=w)
                for p in ('ReBF2','ReMaple') for a,w in [('VirtualAlloc',4),('VirtualFree',3)]]

    def test_vm_scope(self):
        rows=self.rows()
        attach_vm_contracts(rows,dict(vectors='a'*64),dict(vectors='a'*64,allocs=130,frees=126))
        for row in rows:
            self.assertEqual('vm_location' in row,row['project']=='ReMaple')
            self.assertIn('PAGE_READWRITE',row['scope'])

    def test_vm_drift(self):
        sample=dict(vectors='a'*64,allocs=130,frees=126)
        for patch in (dict(vectors='b'*64),dict(allocs=0),dict(frees=125)):
            with self.assertRaises(ValueError):
                attach_vm_contracts(self.rows(),sample,sample|patch)
        for change in (dict(words=0),dict(convention='cdecl'),dict(duplicate=True),dict(isolated='')):
            rows=self.rows()
            rows[-1].update(change)
            with self.assertRaises(ValueError):
                attach_vm_contracts(rows,sample,sample)

    def test_generated_snapshots(self):
        rows=[]
        for name in ('GetEnvironmentStrings','GetEnvironmentStringsW','FreeEnvironmentStringsA','FreeEnvironmentStringsW'):
            release=name.startswith('Free')
            rows.append(dict(project='ReMaple',dll='kernel32.dll',api=name,convention='stdcall',
                             words=int(release),implementation='kernel32.cpp::k_'+('FreeEnvironmentStrings' if release else name)))
        for name,words in [('GetEnvironmentVariableA',3),('SetEnvironmentVariableA',2)]:
            rows.append(dict(project='ReMaple',dll='kernel32.dll',api=name,convention='stdcall',
                             words=words,implementation='kernel32.cpp::k_'+name))
        attach_environment_contracts(rows)
        self.assertTrue(all('abi_only' in r and 'isolated' not in r for r in rows[4:]))
        self.assertEqual([r['error'] for r in rows[:4]],['NULL','NULL','FALSE','FALSE'])
        for r in rows[:4]:
            self.assertIn('snapshot<'+str(r['api'].endswith('W')).lower()+'>',r['environment_location'])
        with self.assertRaises(ValueError):
            attach_environment_contracts(rows[:-1])
        rows[-1]['words']=0
        with self.assertRaises(ValueError):
            attach_environment_contracts(rows)


class VmReplay(unittest.TestCase):
    def setUp(self):
        import json
        from pathlib import Path
        self.data=json.loads((Path(__file__).resolve().parents[1]/'docs/baselines/maple-vm.json').read_text())

    def test_paired_builds(self):
        from tools.vm_evidence import validate
        validate(self.data)
        self.data['audio']['builds']['candidate']='f'*64
        with self.assertRaises(ValueError):
            validate(self.data)

    def test_missing_callback(self):
        from tools.vm_evidence import validate
        self.data['fourth-job']['warm']['candidate']['vm'].pop()
        with self.assertRaises(ValueError):
            validate(self.data)

    def test_mismatched_commit(self):
        from tools.vm_evidence import validate
        self.data['offline'][1]=self.data['offline'][0]
        with self.assertRaises(ValueError):
            validate(self.data)

    def test_missing_api(self):
        from tools.vm_evidence import validate
        self.data['audio']['cold']['delta']['calls'].append('kernel32.dll!VirtualFree')
        with self.assertRaises(ValueError):
            validate(self.data)
