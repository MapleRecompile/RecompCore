import json
import unittest
from unittest.mock import patch

from tools.bf_guest_calls import ATLAS,BASELINE,HIDDEN,attach,collect,SUITES
from tools.python_signatures import annotate,FILE,DLL
from tools.api_ledger import check_called_shape


class GuestCalls(unittest.TestCase):
    def setUp(self):
        self.report=json.loads(BASELINE.read_text())
        self.fixture={'wasm':self.report['d3dx']['wasm'],'import_kinds':{}}
        self.tables={}
        self.rows={}
        for suite in SUITES:
            result=self.report[suite]
            dll=result['dll']
            self.fixture['import_kinds'][dll]={'data':[],'forwarded':[]}
            self.tables[dll]={}
            for api,e in result['entries'].items():
                self.tables[dll][api]=e['rva']
                words=HIDDEN.get(api,e['words'])
                self.rows[api]=dict(project='ReBF2',dll=dll,api=api,owners=e['owners'][:],
                                    guest_export='guest export '+dll+'!'+api,words=words,
                                    argument_bits=[32]*words,convention=e['cc'],returns='this',calls={})

        for api,(_,registers) in ATLAS.items():
            self.rows[api].update(returns='class textureatlas::'+api.split('@')[1]+' *',
                declaration='llvm-undname i686 fastcall/0 + pinned RET 0, '+registers)
        renderer=self.rows['initDll']
        for field in ('words','argument_bits','returns'):
            del renderer[field]
        renderer.update(resolved={'node-startup':1},declaration='i386 frame inputs + plain RET, arity unverified')
        sound=self.rows['getSoundEngine']
        for field in ('convention','words','argument_bits','returns'):
            del sound[field]
        sound.update(resolved={'node-startup':1},
                     declaration='i386 plain RET, no proven stack inputs, convention unresolved')
        dll='msvcp71.dll'
        group=self.report['msvcp']
        self.fixture['import_kinds'][dll]['data']=list(group['objects'])
        for name,e in {**group['objects'],**group['throws']}.items():
            self.tables[dll][name]=e['rva']
            row=self.rows[name]=dict(project='ReBF2',dll=dll,api=name,owners=e['owners'][:],
                                     guest_export='guest export '+dll+'!'+name,calls={})
            if name in group['throws']:
                row.update(convention='cdecl' if name.startswith('?_Nomemory') else 'thiscall',
                           words=0,argument_bits=[],returns='void',declaration='llvm-undname')
            else:
                row['declaration']='i386 PE data export (non-executable section)'

        python=json.loads(FILE.read_text())
        for name in python['functions']:
            row=self.rows[name]
            for key in ('argument_bits','words','returns'):
                del row[key]
        for name,e in self.report['python']['objects'].items():
            self.rows[name]=dict(project='ReBF2',dll=DLL,api=name,owners=e['owners'][:],
                                 guest_export='guest export '+DLL+'!'+name,calls={},
                                 declaration='i386 PE data export (non-executable section)')
            self.tables[DLL][name]=e['rva']
        kinds=self.fixture['import_kinds'][DLL]
        kinds.update(data=list(python['data']),total=47,python='2.3.4')
        annotate(self.rows.values(),python,kinds)

    def apply_report(self):
        attach(self.rows.values(),self.report,self.tables,self.fixture)

    def test_actual_stack(self):
        self.apply_report()
        self.assertEqual(len(self.rows),329)
        for api,row in self.rows.items():
            self.assertTrue((row.get('isolated') or row.get('abi_only')) and row['scope'] and not row['calls'])
            if api in HIDDEN:
                self.assertEqual(row['argument_bits'],[32]*(HIDDEN[api]+1))
                self.assertEqual(row['words'],HIDDEN[api]+1)

    def test_atlas_and_engine(self):
        self.apply_report()
        for api in [*ATLAS,'getSoundEngine']:
            row=self.rows[api]
            check_called_shape(row,partial=True)
            self.assertEqual(row['words'],0)
        self.assertIn('original convention unresolved',self.rows['getSoundEngine']['declaration'])
        for api in ATLAS:
            with self.assertRaisesRegex(ValueError,'fastcall'):
                check_called_shape(dict(self.rows[api],declaration='fastcall'),partial=True)

    def test_renderer_manager(self):
        from tools.api_ledger import checked_blocking
        self.apply_report()
        row=self.rows['initDll']
        check_called_shape(row,partial=True)
        self.assertEqual(row['argument_bits'],[32])
        self.assertIn('class manager',checked_blocking(row,partial=True))
        for change in (dict(calls=1),dict(resolution='static'),dict(words=0),dict(rva=0)):
            self.setUp()
            self.report['renderer']['entries']['initDll'].update(change)
            with self.assertRaisesRegex(ValueError,'dynamic export'):
                self.apply_report()

    def test_factory_drift(self):
        for patch in (dict(resolved={}),dict(owners=['BF2.exe']),dict(calls={'cold':1}),dict(convention='stdcall')):
            self.setUp()
            self.rows['getSoundEngine'].update(patch)
            with self.assertRaisesRegex(ValueError,'dynamic export'):
                self.apply_report()
        for api in ATLAS:
            self.setUp()
            self.report['atlas']['entries'][api]['calls']=1
            with self.assertRaisesRegex(ValueError,'atlas fastcall'):
                self.apply_report()

    def test_reject_drift(self):
        api='D3DXCreateBuffer'
        for field,value in [('rva',0),('cc','cdecl'),('owners',[]),('words',1),('calls',0)]:
            with self.subTest(field=field):
                self.setUp()
                self.report['d3dx']['entries'][api][field]=value
                with self.assertRaises(ValueError):
                    self.apply_report()

    def test_reject_wrong_build(self):
        self.fixture['wasm']='0'*64
        with self.assertRaises(ValueError):
            self.apply_report()

    def test_reject_double_count(self):
        self.rows['D3DXComputeBoundingBox']['calls']['node-startup']=1
        with self.assertRaises(ValueError):
            self.apply_report()

    def test_reject_hidden_argument_drift(self):
        self.rows[next(iter(HIDDEN))]['returns']='void'
        with self.assertRaises(ValueError):
            self.apply_report()

    def test_reject_divergent_execution(self):
        with patch('subprocess.check_output',side_effect=[b'{}',b'{"calls":1}']):
            with self.assertRaisesRegex(ValueError,'divergent'):
                collect(None)

    def test_python_data_and_varargs(self):
        self.apply_report()
        for row in self.rows.values():
            if row['dll']==DLL:
                check_called_shape(row,partial=True)
        obj=self.rows['PyFloat_Type']
        for change in [dict(returns='void'),dict(convention='cdecl'),dict(words=0),
                       dict(calls={'node-startup':1}),dict(declaration='')]:
            with self.assertRaisesRegex(ValueError,'data ABI'):
                check_called_shape(dict(obj,**change),partial=True)
        with self.assertRaisesRegex(ValueError,'fixed words'):
            check_called_shape(dict(self.rows['PyErr_Format'],argument_bits=[64]),partial=True)

    def test_python_shape_drift(self):
        self.report['python']['entries']['PyObject_CallMethod']['words']=3
        with self.assertRaisesRegex(ValueError,'varargs'):
            self.apply_report()

    def test_python_data_drift(self):
        self.report['python']['objects']['Py_NoSiteFlag']['rva']=0
        with self.assertRaisesRegex(ValueError,'invalid Python object'):
            self.apply_report()

    def test_python_missing_object(self):
        del self.report['python']['objects']['PyExc_RuntimeError']
        with self.assertRaisesRegex(ValueError,'incomplete Python object'):
            self.apply_report()

    def test_python_object_alias(self):
        objects=self.report['python']['objects']
        objects['Py_NoSiteFlag']['rva']=self.tables[DLL]['Py_NoSiteFlag']=objects['Py_VerboseFlag']['rva']
        with self.assertRaisesRegex(ValueError,'aliased Python'):
            self.apply_report()

    def test_python_import_count(self):
        self.report['python']['entries']['PyErr_Clear']['calls']-=1
        with self.assertRaisesRegex(ValueError,'Python import count'):
            self.apply_report()

    def test_release_hooks_and_failure_only(self):
        self.apply_report()
        hooks=[r for r in self.rows.values() if r.get('abi_only')]
        self.assertEqual(len(hooks),9)
        self.assertTrue(all(r['dll']=='memory.dll' and 'isolated' not in r for r in hooks))
        failures=[r for r in self.rows.values() if 'failure only' in r['scope'].lower()]
        self.assertEqual(len(failures),24)
        self.assertTrue(all(r['dll']=='d3dx9_25.dll' for r in failures))
        self.assertEqual(self.rows['D3DXCreateBox']['error'],'D3DERR_INVALIDCALL')
        self.assertEqual(self.rows['D3DXCreateEffectCompiler']['error'],'E_FAIL')

    def test_cpp_object_shape(self):
        self.apply_report()
        obj=self.rows[next(iter(self.report['msvcp']['objects']))]
        check_called_shape(obj,partial=True)
        with self.assertRaises(ValueError):
            check_called_shape(dict(obj,words=0),partial=True)

    def test_cpp_evidence_drift(self):
        for group,key,value in [('objects','owners',[]),('throws','trace',''),('throws','wasm','0'*64)]:
            with self.subTest(key=key):
                self.setUp()
                next(iter(self.report['msvcp'][group].values()))[key]=value
                with self.assertRaises(ValueError):
                    self.apply_report()

    def test_linked_fx_precedes_host_fallback(self):
        for api in ('D3DXCreateEffect','D3DXLoadSurfaceFromSurface'):
            row=self.rows[api]
            del row['guest_export']
            row['candidate']='web/boot.mjs'
        self.apply_report()
        for api in ('D3DXCreateEffect','D3DXLoadSurfaceFromSurface'):
            self.assertNotIn('candidate',self.rows[api])
            self.assertEqual(self.rows[api]['guest_export'],'guest export d3dx9_25.dll!'+api)

    def test_reject_unconfirmed_host_override(self):
        for change in (dict(candidate='other'),dict(candidate='web/boot.mjs',owners=[]),
                       dict(candidate='web/boot.mjs',implementation='host')):
            self.setUp()
            row=self.rows['D3DXCreateEffect']
            del row['guest_export']
            row.update(change)
            with self.assertRaises(ValueError):
                self.apply_report()


class FinalMemory(unittest.TestCase):
    def setUp(self):
        from tools.bf_memory_final import TYPES
        self.archive=json.loads(BASELINE.with_name('bf-memory-final.json').read_text())
        self.fixture=json.loads(BASELINE.with_name('bf-import-parity.json').read_text())
        self.memory=json.loads(BASELINE.read_text())['memory']
        self.rows=[]
        for api,entry in self.memory['entries'].items():
            name=api[1:].split('@')[0]
            if name not in TYPES:continue
            kind,n=TYPES[name]
            self.rows.append(dict(project='ReBF2',dll='memory.dll',api=api,convention='cdecl',
                                  words=n,argument_bits=[32]*n,returns=kind,calls={},
                                  abi_only=f"memory_exports.mjs ({entry['calls']})"))

    def apply(self):
        from tools.bf_memory_final import attach
        attach(self.rows,self.archive,self.fixture,self.memory)

    def test_original_observations(self):
        self.apply()
        self.assertEqual(len(self.rows),9)
        for row in self.rows:
            self.assertIn('memory_final.mjs',row['isolated'])
            self.assertNotIn('abi_only',row)
            self.assertFalse(row['calls'])
            cases=[c for c in self.archive['reference']['cases'] if c['api']==row['api']]
            self.assertEqual(len({c['before'][0] for c in cases}),3)
            for case in cases:
                expected=case['before'].copy()
                expected[4]+=4
                expected[8]=self.archive['reference']['ret']
                if row['returns']!='void':expected[0]=0
                if row['returns']=='__int64':expected[2]=0
                self.assertEqual(case['after'],expected)

    def test_reject_drift(self):
        for field in ('returns','words','convention','abi_only'):
            self.setUp()
            self.rows[0][field]=None
            with self.assertRaises(ValueError):self.apply()
        self.setUp()
        self.archive['reference']['cases'][0]['after'][0]^=1
        with self.assertRaises(ValueError):self.apply()
        self.setUp()
        self.archive['replay']['wasm']='wrong'
        with self.assertRaises(ValueError):self.apply()
