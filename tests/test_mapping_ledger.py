import hashlib
import unittest
from tools.api_ledger import NAMED_MAPPINGS, attach_named_mappings, ROOT, attach_mapping_contracts, attach_dispatch, WINSOCK_SCOPE


class MappingLedger(unittest.TestCase):
    def setUp(self):
        digest=hashlib.sha256((ROOT/'tests/mapping_cases.json').read_bytes()).hexdigest()
        self.io=dict(mapping_vectors=digest)
        self.rows=[]
        counts={}
        for api,width,handler in [('CreateFileMappingA',6,'create_mapping'),
                                  ('MapViewOfFile',5,'map_view'),('UnmapViewOfFile',1,'unmap_view')]:
            counts['kernel32.dll!'+api]=30
            base=dict(dll='kernel32.dll',api=api,words=width,convention='stdcall',scope='')
            self.rows.append(dict(base,project='ReBF2',candidate='web/boot.mjs',isolated='kernel_dispatch.mjs'))
            binding=dict(source='runtime/resources/wz-mapping.cpp',handler=handler,arguments=str(width))
            self.rows.append(dict(base,project='ReMaple',project_bindings=[binding],isolated='io::'+handler))
        self.kernel=dict(self.io,counts=counts)

    def test_shared_vectors(self):
        attach_mapping_contracts(self.rows,self.io,self.kernel)
        self.assertTrue(all('read-only' in row['scope'] for row in self.rows))

    def test_drift(self):
        for target,change in [(self.io,dict(mapping_vectors='')), (self.kernel,dict(counts={})),
                              (self.rows[0],dict(words=5)), (self.rows[1],dict(project_bindings=[])),
                              (self.rows[2],dict(candidate='other')), (self.rows[3],dict(duplicate=True))]:
            with self.subTest(change=change):
                original=target.copy()
                target.update(change)
                with self.assertRaises(ValueError):
                    attach_mapping_contracts(self.rows,self.io,self.kernel)
                target.update(original)
        with self.assertRaises(ValueError):
            attach_mapping_contracts(self.rows[:-1],self.io,self.kernel)

    def test_named_handles(self):
        rows=[dict(project='ReMaple',dll='kernel32.dll',api=api,words=n,convention='stdcall',
                   project_bindings=[dict(source='runtime/resources/wz-mapping.cpp',handler=handler,arguments=str(n))])
              for api,(n,handler,_) in NAMED_MAPPINGS.items()]
        attach_named_mappings(rows)
        self.assertEqual([r['error'] for r in rows],['NULL','NULL','FALSE'])
        with self.assertRaises(ValueError):
            attach_named_mappings(rows[:-1])
        rows[0]['project_bindings'][0]['handler']='open_mapping_w'
        with self.assertRaises(ValueError):
            attach_named_mappings(rows)

    def test_socket_imports(self):
        probe=dict(wasm='build',audited=[])
        for dll in ('wsock32.dll','ws2_32.dll'):
            for api,width in [('connect',3),('listen',2),('accept',3)]:
                key=dll+'!'+api
                row=dict(dll=dll,api=api,words=width,candidate='web/offline.mjs',convention='stdcall')
                sample=dict(wasm='build',counts={key:1},words={key:width},trace='a'*64)
                if api in ('listen','accept'):
                    with self.assertRaisesRegex(ValueError,'missing loopback stream'):
                        attach_dispatch({key:row},probe,dict(winsock=sample),'winsock',WINSOCK_SCOPE)
                    sample['counts'][key]=6
                attach_dispatch({key:row},probe,dict(winsock=sample),'winsock',WINSOCK_SCOPE)
                self.assertIn('isolated',row)
                self.assertNotIn('abi_only',row)
