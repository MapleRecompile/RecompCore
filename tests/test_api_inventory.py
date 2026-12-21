import unittest
from tools.api_ledger import attach_guest_debug, check_inventory


class Inventory(unittest.TestCase):
    def setUp(self):
        self.sample=dict(wasm='a'*64,trace='b'*64,queries=5,outputs=4,events=2)
        self.fixture=dict(wasm=self.sample['wasm'],guest_debug=self.sample)
        self.rows=[
            dict(project='ReBF2',dll='kernel32.dll',api=api,status='implemented',
                 candidate='web/boot.mjs',convention='stdcall',calls={},absent={},resolved={},
                 words=n,argument_bits=[32]*n,**{prior:'kernel_dispatch.mjs (1)'})
            for api,n,prior in [('IsDebuggerPresent',0,'abi_only'),('OutputDebugStringA',1,'isolated')]]

    def test_pair(self):
        with self.assertRaises(ValueError):check_inventory(self.rows,{})
        attach_guest_debug(self.rows,self.fixture)
        check_inventory(self.rows,{})
        self.rows[0]['status']='conflict'
        with self.assertRaises(ValueError):check_inventory(self.rows,{})

    def test_drift(self):
        for change in (dict(events=0),dict(wasm='c'*64),dict(trace='')):
            with self.assertRaises(ValueError):
                attach_guest_debug(self.rows,dict(self.fixture,guest_debug=dict(self.sample,**change)))
        with self.assertRaises(ValueError):attach_guest_debug([self.rows[0].copy()],self.fixture)
        self.rows[0]['argument_bits']=[32]
        with self.assertRaises(ValueError):attach_guest_debug(self.rows,self.fixture)

    def test_optional_probe_only(self):
        probe=dict(project='ReMaple',dll='kernel32.dll',api='FlsAlloc',status='missing',
                   absent={'chrome-offline':3},calls={},resolved={})
        check_inventory([probe],{})
        for change in (dict(project='ReBF2'),dict(api='TlsAlloc'),dict(absent={},status='stub')):
            with self.assertRaises(ValueError):check_inventory([dict(probe,**change)],{})


class RegistryChecks(unittest.TestCase):
    def test_kit_precedence(self):
        from pathlib import Path
        from recompcore.registry import kit_registry,bind_dx_shims,check_kit_duplicates
        kit=Path(__file__).resolve().parents[1]/'vendor/recomp-kit'
        table=kit_registry(kit/'runtime')
        bind_dx_shims(table,kit)
        check_kit_duplicates(table)
        chain=table.chains['winmm.dll','waveOutOpen']
        chain.reverse()
        with self.assertRaises(ValueError):check_kit_duplicates(table)
        chain.reverse()
        table.chains['shfolder.dll','SHGetFolderPathA'].append(chain[0])
        with self.assertRaises(ValueError):check_kit_duplicates(table)
        table.duplicates.add(('other.dll','Other'))
        with self.assertRaises(ValueError):check_kit_duplicates(table)

    def test_shared_signatures(self):
        from recompcore.registry import check_shared_abi
        left=dict(project='ReMaple',dll='kernel32.dll',api='Example',returns='WINBOOL',
                  convention='stdcall',words=2,argument_bits=[32,32])
        right=dict(left,project='ReBF2',dll='KERNEL32.dll',returns='BOOL')
        self.assertEqual(check_shared_abi([left,right]),{('kernel32.dll','Example')})
        for patch in (dict(words=1),dict(argument_bits=[64]),dict(convention='cdecl'),
                      dict(project='ReMaple'),dict(returns='int')):
            with self.assertRaises(ValueError):check_shared_abi([left,dict(right,**patch)])
        with self.assertRaises(ValueError):check_shared_abi([left,right,left])
        left.update(dll='msvcrt.dll',api='_except_handler3',returns='EXCEPTION_DISPOSITION')
        right=dict(left,project='ReBF2',returns='int')
        check_shared_abi([left,right])
        with self.assertRaises(ValueError):check_shared_abi([dict(left,api='other'),dict(right,api='other')])

    def test_duplicate_project_alias(self):
        import json
        from pathlib import Path
        from unittest.mock import patch
        from tools.api_matrix import maple_bindings
        data=dict(registrations=[dict(interface='TEST.dll!ord12')],aliases=[dict(interface='test.dll!#12')])
        with patch('subprocess.check_output',return_value=json.dumps(data)):
            with self.assertRaisesRegex(ValueError,'duplicate project registration'):
                maple_bindings(Path('.'))

    def test_checked_in_return_tables_cover_all_called_signatures(self):
        import csv
        from pathlib import Path
        folder=Path(__file__).resolve().parents[1]/'docs/plan'
        def read(name):
            with (folder/(name+'.csv')).open() as source:
                return list(csv.DictReader(source))
        def signatures(rows):
            table={(r['dll'],r['api']):(r['convention'],r['stack_words']) for r in rows}
            self.assertEqual(len(table),len(rows))
            return table
        ledger=read('api-ledger')
        for project,name in [('ReBF2','bf-return-checks'),('ReMaple','maple-return-checks')]:
            actual=[r for r in ledger if r['project']==project and r['calls']]
            self.assertEqual(signatures(read(name)),signatures(actual))
