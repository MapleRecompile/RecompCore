import unittest
from recompcore.registry import Contract, Registry
from tools.api_matrix import inventory


class RegistryTests(unittest.TestCase):
    def test_ansi_string_resource(self):
        from recompcore.registry import startup_contracts
        entry=startup_contracts().resolve('USER32.dll','LoadStringA')
        self.assertEqual((entry.words,entry.returns),(4,'int'))
        entry.check(40,60)

    def test_session_blob_contracts(self):
        import json
        from pathlib import Path
        from recompcore.registry import bf_contracts, annotate, annotate_declaration
        table=bf_contracts()
        declarations=json.loads((Path(__file__).parents[1]/'docs/baselines/win32-x86.json').read_text())
        for api,other in [('CryptProtectData','CryptUnprotectData'),('CryptUnprotectData','CryptProtectData')]:
            row=dict(dll='crypt32.dll',api=api)
            annotate(row,table)
            annotate_declaration(row,declarations)
            self.assertEqual((row['words'],row['returns'],row['error'],row['browser'],row['blocking']),
                             (7,'WINBOOL','FALSE','webcrypto',True))
            self.assertEqual(row['argument_bits'],[32]*7)
            table.resolve('CRYPT32.dll',api).check(40,72)
            with self.assertRaisesRegex(ValueError,'missing DATA_BLOB'):
                annotate_declaration(row,{})
            annotate_declaration(row,{'crypt32.dll!'+api:declarations['crypt32.dll!'+other]})
            self.assertEqual(row['status'],'conflict')
        self.assertIs(table.resolve('winmm.dll','mixerClose').blocking,False)

    def test_register_arguments_do_not_pop_stack(self):
        Contract('fastcall',0,'factory').check(0xfffffffc,0)
        Contract('fastcall',2,'factory').check(40,52)
        for words in (True,-1,None,1.0):
            with self.assertRaises(ValueError):
                Contract('fastcall',words,'factory').check(40,44)

    def test_openal_guest_prototypes(self):
        import json
        from pathlib import Path
        from recompcore.registry import annotate_declaration, bf_contracts, annotate
        declarations=json.loads((Path(__file__).parents[1]/'docs/baselines/openal-x86.json').read_text())
        contracts=bf_contracts()
        for identity,(result,params,widths,cc) in declarations.items():
            dll,api=identity.split('!')
            row=dict(dll=dll,api=api)
            annotate(row,contracts)
            self.assertEqual(row['words'],len(params))
            self.assertEqual(row['convention'],cc)
            annotate_declaration(row,declarations)
            self.assertEqual(row['declaration'],f'Emscripten OpenAL i686 cdecl/{len(params)}')
            self.assertEqual(row['argument_bits'],widths)
        base=dict(dll='bf2openal.dll',api='alcMakeContextCurrent')
        for change in [dict(words=2),dict(returns='void'),dict(convention='stdcall')]:
            row=dict(base,**change)
            annotate_declaration(row,declarations)
            self.assertEqual(row['status'],'conflict')
        with self.assertRaisesRegex(ValueError,'missing Emscripten OpenAL'):
            annotate_declaration(base,{})

    def test_ordinal_declarations_and_bindings(self):
        import json
        from pathlib import Path
        from recompcore.registry import annotate_declaration, ORDINAL_NAMES
        from tools.api_matrix import check_ordinal_bindings
        declarations=json.loads((Path(__file__).parents[1]/'docs/baselines/win32-x86.json').read_text())
        bindings={}
        for (dll,api),name in ORDINAL_NAMES.items():
            row=dict(dll=dll,api=api)
            annotate_declaration(row,declarations)
            self.assertTrue(row['declaration'].endswith(' via '+name))
            if dll=='oleaut32.dll':
                bindings[dll,api]=[dict(alias_of=dll+'!'+name)]
        ws='ws2_32.dll'
        for api in ('#115','WSAStartup'):
            bindings[ws,api]=[dict(handler='startup',source='winsock.cpp',arguments='2')]
        check_ordinal_bindings(bindings)
        bindings[ws,'#115'][0]['handler']='other'
        with self.assertRaisesRegex(ValueError,'ordinal binding mismatch'):
            check_ordinal_bindings(bindings)
        bindings[ws,'#115'][0]['handler']='startup'
        bindings['oleaut32.dll','#11']=bindings['oleaut32.dll','#10']
        with self.assertRaisesRegex(ValueError,'ordinal binding mismatch'):
            check_ordinal_bindings(bindings)
        for change in [dict(words=3),dict(convention='cdecl'),dict(returns='void')]:
            row=dict(dll='dsound.dll',api='#2',**change)
            annotate_declaration(row,declarations)
            self.assertEqual(row['status'],'conflict')
        unrelated=dict(dll='other.dll',api='#2')
        annotate_declaration(unrelated,declarations)
        self.assertNotIn('declaration',unrelated)

    def test_interlocked_stack(self):
        from types import SimpleNamespace
        from tools.win32_signatures import interlocked_stack
        from recompcore.registry import annotate_declaration
        def ins(op,args):
            return SimpleNamespace(address=16,mnemonic=op,op_str=args)
        arg=ins('mov','ecx, dword ptr [esp + 4]')
        op=ins('lock xadd','dword ptr [ecx], eax')
        end=ins('ret','4')
        self.assertEqual(interlocked_stack([arg,op,end]),1)
        for seq in ([arg,end],[arg,op],[arg,arg,op,end],[arg,op,ins('ret','8')],
                    [arg,op,ins('jne','0x18'),end],[arg,op,ins('ret','')]):
            with self.assertRaises(ValueError):
                interlocked_stack(seq)
        row=dict(dll='kernel32.dll',api='InterlockedIncrement',words=1,convention='stdcall')
        key='kernel32.dll!InterlockedIncrement'
        with self.assertRaisesRegex(ValueError,'missing XP'):
            annotate_declaration(row,{})
        for shape in (['LONG',['LONG'],[32]],['LONG',['volatile LONG *'],[32],'cdecl']):
            bad=row.copy()
            annotate_declaration(bad,{key:shape})
            self.assertEqual(bad['status'],'conflict')

    def test_zlib_prototypes(self):
        import json
        from pathlib import Path
        from recompcore.registry import annotate_declaration, annotate, bf_contracts
        declarations=json.loads((Path(__file__).parents[1]/'docs/baselines/zlib-x86.json').read_text())
        contracts=bf_contracts()
        self.assertEqual(len(declarations),9)
        for identity,(_,params,_,_) in declarations.items():
            dll,api=identity.split('!')
            row=dict(dll=dll,api=api)
            annotate(row,contracts)
            annotate_declaration(row,declarations)
            self.assertNotEqual(row.get('status'),'conflict')
            self.assertEqual(row['declaration'],f'zlib 1.3.1 i686 cdecl/{len(params)}')
            self.assertEqual(row['argument_bits'],[32]*len(params))
        init=dict(dll='zlib122.dll',api='inflateInit2_')
        for change in [dict(returns='void'),dict(words=3),dict(convention='stdcall')]:
            row=dict(init,**change)
            annotate_declaration(row,declarations)
            self.assertEqual(row['status'],'conflict')
        with self.assertRaisesRegex(ValueError,'missing zlib'):
            annotate_declaration(init,{})

    def test_locked_crt_export_slots(self):
        from tools.api_ledger import check_crt_exports
        words={'??3@YAXPAX@Z':1,'__p__commode':0,'__set_app_type':1,'__dllonexit':3,'__getmainargs':5}
        rows=[dict(project='ReBF2',dll='msvcr71.dll',api=api,convention='cdecl',words=n,
                   argument_bits=[32]*n) for api,n in words.items()]
        maple=dict(rows[-2],project='ReMaple')
        check_crt_exports([*rows,maple],words)
        self.assertNotIn('declaration',maple)
        self.assertIn('cdecl/3',rows[-2]['declaration'])
        for change in [dict(convention='stdcall'),dict(words=4),dict(argument_bits=[32,64])]:
            with self.assertRaisesRegex(ValueError,'stack mismatch'):
                check_crt_exports([*rows[:-1],dict(rows[-1],**change)],words)
        with self.assertRaisesRegex(ValueError,'missing CRT'):
            check_crt_exports(rows[:-1],words)

    def test_optional_decorated_symbols(self):
        from tools.api_ledger import check_optional_exports
        delete=dict(project='ReBF2',dll='msvcrt.dll',api='??3@YAXPAX@Z',words=1,
                    returns='void',argument_bits=[32],convention='cdecl')
        bink=dict(project='ReBF2',dll='binkw32.dll',api='_BinkOpen@8',words=2,convention='stdcall')
        evidence=dict(bink=dict(words={'_BinkOpen@8':2}),delete=delete['api'])
        check_optional_exports([delete,bink],evidence)
        self.assertIn('stdcall/2',bink['declaration'])
        self.assertIn('cdecl/1',delete['declaration'])
        for patch in [dict(words=1),dict(convention='cdecl'),dict(api='_BinkOpen@4')]:
            with self.assertRaisesRegex(ValueError,'Bink export mismatch'):
                check_optional_exports([delete,dict(bink,**patch)],evidence)
        with self.assertRaisesRegex(ValueError,'operator delete ABI'):
            check_optional_exports([dict(delete,argument_bits=[64]),bink],evidence)

    def test_stack(self):
        r = Registry()
        c = Contract('stdcall', 2, 'wait')
        r.register('kernel32.dll', '#1', c)
        r.resolve('KERNEL32.dll', '#1').check(40,52)
        with self.assertRaises(ValueError): c.check(40,44)
        with self.assertRaises(ValueError): r.register('kernel32.dll', '#1', c)
        with self.assertRaises(ValueError): r.register('kernel32.dll', '#1', Contract('cdecl', None, 'other'))
        with self.assertRaises(KeyError): r.resolve('kernel32.dll','unknown')
        Contract('cdecl', None, 'crt').check(40,44)
        with self.assertRaises(ValueError): Contract('unknown', None, '').check(40,44)

    def test_matrix(self):
        event = dict(project='a', scene='load', dll='x', api='#1', count=7)
        rows = inventory({'a':[('app','X','#1')]}, [event,event,dict(event,api='dynamic')])
        self.assertEqual(rows[0]['calls']['load'],14)
        self.assertEqual(rows[1]['owners'],[])

    def test_resolution_is_not_execution(self):
        e = dict(project='p', scene='load', dll='X', api='#7', count=1, found=True)
        row, = inventory({'p':[]}, [e,dict(e,found=False)])
        self.assertEqual(row['calls'],{})
        self.assertEqual(row['resolved'],{'load':1})
        self.assertEqual(row['absent'],{'load':1})
        with self.assertRaises(ValueError):
            inventory({'p':[]},[dict(e,found='false')])

    def test_contracts(self):
        from recompcore.registry import annotate,kernel_contracts
        table = kernel_contracts()
        row = dict(dll='kernel32.dll',api='ReadFile',status='unverified')
        annotate(row,table)
        self.assertEqual(row['argument_bits'],[32]*5)
        self.assertTrue(row['blocking'])
        self.assertEqual(row['status'],'unverified')
        row['words']=4
        annotate(row,table)
        self.assertEqual(row['status'],'conflict')

    def test_oleaut_macro(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from recompcore.registry import kit_registry
        with TemporaryDirectory() as tmp:
            source=Path(tmp)/'oleaut32.cpp'
            source.write_text('#define O(name, n) {"OLEAUT32.dll", #name, n, o_##name}\n'
                              'O(VariantInit, 1), O(VariantCopy, 2),\n#undef O\n')
            table=kit_registry(Path(tmp))
            self.assertEqual(table.resolve('oleaut32.dll','VariantCopy').words,2)
            source.write_text('O(VariantInit, 1)')
            with self.assertRaises(ValueError):
                kit_registry(Path(tmp))

    def test_scene_evidence(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools.scene_calls import events
        with TemporaryDirectory() as tmp:
            bf,maple=Path(tmp)/'bf.json',Path(tmp)/'maple.json'
            bf.write_text('{"calls":{}}')
            groups={'S8_API x!ord1 17':1,'S8_BOUNDARY imports=17':1,'S11_RESOLVE x!#1 1':3}
            maple.write_text(json.dumps(groups))
            row, = inventory({'ReMaple':[]},events(bf,maple))
            self.assertEqual(row['resolved'],{'chrome-offline':3})
            self.assertEqual(row['calls'],{'chrome-offline':17})
            groups['S8_API x!ord1 17']=2
            maple.write_text(json.dumps(groups))
            with self.assertRaises(ValueError):
                list(events(bf,maple))

    def test_maple_ecx_receiver(self):
        from tools.api_matrix import RAW_NAME,maple_stack_binding
        entry=dict(source='runtime/startup.cpp',handler='raw_type_name',arguments='0')
        source='static void raw_type_name(X86 *c) { const uint32_t descriptor = c->r[R_ECX]; set_eax(c, descriptor + 8); }'
        self.assertEqual(maple_stack_binding(RAW_NAME,entry,source),('thiscall',0))
        self.assertEqual(maple_stack_binding(('fixture','other'),entry,source),('stdcall',0))
        with self.assertRaises(ValueError):
            maple_stack_binding(RAW_NAME,entry,source.replace('R_ECX','R_EDX'))
        with self.assertRaises(ValueError):
            maple_stack_binding(RAW_NAME,dict(entry,arguments='1'),source)

    def test_called_widths(self):
        from tools.api_ledger import check_called_shape
        row=dict(dll='fixture.dll',api='sample',calls={'cold':1},convention='cdecl',words=3,returns='int',declaration='fixture',
                 argument_bits=[32,64])
        check_called_shape(row)
        check_called_shape(dict(row,words=None,declaration='MinGW i686 cdecl/3+...'))
        check_called_shape(dict(row,words=0,argument_bits=[]))
        check_called_shape(dict(row,calls={},words=None))
        for patch in [dict(declaration=''),dict(returns='unknown'),dict(words=None),dict(words=True),dict(status='conflict'),dict(convention='unknown'),
                      dict(argument_bits=[]),dict(argument_bits=[16,80]),
                      dict(words=None,declaration='MinGW i686 cdecl/2+...')]:
            with self.assertRaisesRegex(ValueError,'incomplete called ABI'):
                check_called_shape(dict(row,**patch))

    def test_ledger_scope(self):
        from tools.api_ledger import classify
        row=dict(project='ReBF2',dll='ole32.dll',api='CoInitialize',calls={'node-startup':1},
                 candidate='web/boot.mjs',status='unverified',resolved={},absent={})
        key=('ReBF2','ole32.dll','CoInitialize')
        self.assertEqual(classify(row,{})[0],'unverified')
        self.assertEqual(classify(row,{key:1})[0],'partial')
        with self.assertRaises(ValueError):
            classify(row,{key:2})
        self.assertEqual(classify(dict(row,status='stub'),{})[0],'missing')
        self.assertEqual(classify(dict(row,status='conflict'),{key:1})[0],'unverified')
        from recompcore.registry import kernel_contracts
        kernel_contracts().resolve('Ole32.dll','CoInitialize').check(40,48)

    def test_caller_cleanup_and_alias_width(self):
        from recompcore.registry import startup_contracts,annotate
        from tools.api_matrix import merge_signatures
        rows=startup_contracts()
        rows.resolve('msvcrt.dll','memcpy').check(100,104)
        rows.resolve('IDirect3D9','CreateDevice').check(100,132)
        row=dict(dll='msvcrt.dll',api='memcpy',status='unverified',convention='cdecl',words=None)
        annotate(row,rows)
        merge_signatures(row,{('cdecl',None),('cdecl',3)})
        self.assertEqual((row['words'],row['status']),(3,'unverified'))
        merge_signatures(row,{('stdcall',3),('cdecl',3)})
        self.assertEqual(row['status'],'conflict')
        self.assertIsNone(rows.resolve('msvcrt.dll','sprintf').words)

    def test_winmm_build_profile(self):
        from tools.api_matrix import winmm_default
        option='option(V083_CORE_WINMM "devices" OFF)'
        self.assertFalse(winmm_default(option))
        wasm=option.replace('OFF','${EMSCRIPTEN}')+"""
if(V083_CORE_WINMM)
    set_property(SOURCE startup.cpp ../backends/audio/miles.cpp APPEND PROPERTY COMPILE_DEFINITIONS V083_CORE_WINMM=1)
endif()"""
        self.assertTrue(winmm_default(wasm))
        for invalid in (wasm.replace('startup.cpp ',''),wasm.replace('=1','=0'),option+'\n'+wasm):
            with self.assertRaises(ValueError):
                winmm_default(invalid)

    def test_winmm_default_and_opt_in(self):
        from tools.api_matrix import maple_winmm
        from tools.api_ledger import classify
        from recompcore.registry import startup_contracts,annotate
        entry=dict(source='backends/audio/miles.cpp',arguments='5',handler='mixer_no_driver')
        base=dict(project='ReMaple',dll='winmm.dll',api='mixerOpen',convention='stdcall',
                  words=6,implementation='misc.cpp::m_mixerNoDriver',status='unverified')
        for bindings in ([entry,entry],[dict(entry,arguments='6')],[dict(entry,handler='other')]):
            row=base.copy()
            maple_winmm(row,bindings)
            annotate(row,startup_contracts())
            self.assertEqual(row['status'],'conflict')
        maple_winmm(base,[entry])
        annotate(base,startup_contracts())
        self.assertEqual((base['words'],base['replaced_words']),(5,6))
        self.assertNotEqual(base['status'],'conflict')
        capture=dict(entry,arguments='6',handler='wave_input_open')
        row=dict(project='ReMaple',dll='winmm.dll',api='waveInOpen',status='stub',
                 calls={},absent={},resolved={},project_bindings=[capture],isolated='sound::wave_input_open')
        maple_winmm(row,[capture])
        status,detail=classify(row,{})
        self.assertEqual(status,'missing')
        self.assertIn('V083_CORE_WINMM',detail)
        self.assertIn('sound::wave_input_open',detail)
        del row['opt_in']
        maple_winmm(row,[capture],enabled=True)
        self.assertTrue(row['wasm_winmm'])
        self.assertEqual(classify(row,{})[0],'partial')
        del row['isolated']
        self.assertEqual(classify(row,{})[0],'unverified')

    def test_stack_provenance(self):
        from tools.api_ledger import attach_stacks
        row=dict(project='ReBF2',dll='dsound.dll',api='#2',calls={'node-startup':3})
        data=dict(wasm='a',checked={'DSOUND.dll!2':2},deferred={'DSOUND.dll!2':1})
        with self.assertRaisesRegex(ValueError,'incomplete callback'):
            attach_stacks([row],data,dict(data,resumed={}))
        data['resumed']=data['deferred']
        with self.assertRaises(ValueError):
            attach_stacks([row],dict(wasm='b'),data)
        attach_stacks([row],data,data)
        self.assertEqual((row['checked'],row['deferred']),(2,1))
        with self.assertRaises(ValueError):
            attach_stacks([dict(row,calls={'node-startup':1})],data,data)

class Declarations(unittest.TestCase):
    def test_x86(self):
        from recompcore.registry import annotate_declaration
        from pathlib import Path
        import json
        declarations=json.loads((Path(__file__).parents[1]/'docs/baselines/win32-x86.json').read_text())
        point=dict(dll='user32.dll',api='PtInRect')
        annotate_declaration(point,declarations)
        self.assertEqual((point['argument_bits'],point['words']),([32,64],3))
        bad=dict(dll='winmm.dll',api='mixerOpen',words=6,convention='stdcall')
        annotate_declaration(bad,declarations)
        self.assertEqual(bad['status'],'conflict')
        self.assertEqual(bad['words'],6)
        other=dict(dll='another.dll',api='PtInRect')
        annotate_declaration(other,declarations)
        self.assertNotIn('words',other)

    def test_com_slots(self):
        from recompcore.registry import annotate_declaration
        from pathlib import Path
        import json
        declarations=json.loads((Path(__file__).parents[1]/'docs/baselines/win32-x86.json').read_text())
        clear=dict(dll='idirect3ddevice9',api='Clear')
        annotate_declaration(clear,declarations)
        self.assertEqual(clear['words'],7)
        self.assertEqual(clear['declaration'],'MinGW i686 stdcall/7 slot 43')
        for receiver,slot in [('IDirect3DSurface9 *',43),('IDirect3DDevice9 *',-1)]:
            with self.assertRaisesRegex(ValueError,'COM slot'):
                annotate_declaration(clear,{'idirect3ddevice9!Clear':['HRESULT',[receiver],[32],slot]})

    def test_crt_fixed_arguments(self):
        from recompcore.registry import annotate_declaration
        from pathlib import Path
        import json
        declarations=json.loads((Path(__file__).parents[1]/'docs/baselines/win32-x86.json').read_text())
        row=dict(dll='msvcr71.dll',api='ldexp')
        annotate_declaration(row,declarations)
        self.assertEqual((row['convention'],row['words'],row['argument_bits']),('cdecl',3,[64,32]))
        bad=dict(dll='msvcr71.dll',api='ldexp',convention='stdcall',words=3)
        annotate_declaration(bad,declarations)
        self.assertEqual(bad['status'],'conflict')
        self.assertNotIn('msvcr71.dll!_CIpow',declarations)

    def test_variadic_prefix_does_not_set_total_width(self):
        import json
        from pathlib import Path
        from recompcore.registry import annotate_declaration
        declarations=json.loads((Path(__file__).parents[1]/'docs/baselines/win32-x86.json').read_text())
        for dll,api,n in [('msvcr71.dll','_snprintf',3),('msvcr71.dll','sprintf',2),
                          ('msvcrt.dll','sscanf',2),('user32.dll','wsprintfA',2)]:
            row=dict(dll=dll,api=api)
            annotate_declaration(row,declarations)
            self.assertIsNone(row['words'])
            self.assertEqual(row['argument_bits'],[32]*n)
            self.assertEqual(row['declaration'],f'MinGW i686 cdecl/{n}+...')
            for patch in [dict(words=n),dict(convention='stdcall')]:
                bad=dict(row,**patch)
                annotate_declaration(bad,declarations)
                self.assertEqual(bad['status'],'conflict')

    def test_checked_bf_method(self):
        from recompcore.registry import annotate_bf_method
        row=dict(project='ReBF2',dll='idirect3dquery9',api='GetData',returns='HRESULT',
                 convention='stdcall',declaration='MinGW i686 stdcall/4 slot 7')
        for bad in [dict(project='ReMaple'),dict(declaration=''),dict(status='conflict')]:
            with self.assertRaises(ValueError):
                annotate_bf_method(dict(row,**bad),'web/d3d9.mjs')
        with self.assertRaises(ValueError):
            annotate_bf_method(row,'web/input.mjs')
        annotate_bf_method(row,'web/d3d9.mjs')
        self.assertEqual((row['error'],row['browser'],row['blocking']),('FAILED(hr)','WebGPU',True))

    def test_gameplay_dispatch(self):
        from recompcore.registry import bf_contracts
        table=bf_contracts()
        ctor=table.resolve('NovintHFX.dll','??0Vect3@NovintHFX@@QAE@ABN00@Z')
        ctor.check(100,116)
        with self.assertRaises(ValueError):
            ctor.check(100,120)
        table.resolve('msvcr71.dll','_CIpow').check(100,104)
        table.resolve('bf2openal.dll','alBufferData').check(100,104)
        self.assertEqual(table.resolve('zlib122.dll','inflateInit2_').words,4)
        self.assertIsNone(table.resolve('msvcr71.dll','sscanf').words)

    def test_dx_fallback_precedence(self):
        from pathlib import Path
        from recompcore.registry import Registry,Contract,bind_dx_shims
        kit=Path(__file__).resolve().parents[1]/'vendor/recomp-kit'
        table=Registry()
        table.duplicates=set()
        for api,n in [('waveOutOpen',6),('waveOutClose',2),('waveInOpen',6)]:
            table.register('winmm.dll',api,Contract('stdcall',n,'stub',status='stub'))
        bind_dx_shims(table,kit)
        self.assertEqual(table.resolve('WINMM.dll','waveOutOpen').implementation,'../dx/waveout.cpp::open_wave')
        self.assertEqual(table.resolve('WINMM.dll','waveOutClose').status,'conflict')
        self.assertEqual(table.resolve('WINMM.dll','waveInOpen').status,'stub')
        self.assertEqual(table.resolve('DINPUT8.dll','DirectInput8Create').words,5)
        self.assertEqual(len(table.duplicates),2)

    def test_maple_vtable(self):
        from pathlib import Path
        from recompcore.registry import annotate_declaration
        from tools.maple_com import check
        import json
        root=Path(__file__).resolve().parents[1]
        kit=root/'vendor/recomp-kit'
        key='d3d8.dll!IDirect3D8::CreateDevice'
        data=json.loads((root/'docs/baselines/win32-x86.json').read_text())
        self.assertIn('methods[15]',check(kit,data)[key])
        row=dict(dll='d3d8.dll',api='IDirect3D8::CreateDevice')
        annotate_declaration(row,data)
        self.assertEqual(row['words'],7)
        data[key][3]=14
        with self.assertRaises(ValueError):
            check(kit,data)
        data[key][1][0]='IDirect3D9 *'
        with self.assertRaises(ValueError):
            annotate_declaration(row,data)

    def test_maple_dispatch_metadata(self):
        from recompcore.registry import annotate_maple_method
        row=dict(project='ReMaple',dll='dsound.dll',api='IDirectSoundBuffer::Lock',
                 convention='stdcall',declaration='MinGW i686 stdcall/8 slot 11',returns='HRESULT')
        src='build/wasm/generated/s4_dsound.cpp::g_dsbuffer[11]=Buffer_Lock'
        for bad in [dict(project='ReBF2'),dict(declaration=''),dict(status='conflict'),
                    dict(api='IDirectSoundBuffer::Other'),dict(returns='ULONG'),
                    dict(api='IDirect3D8::Lock')]:
            with self.assertRaises(ValueError):
                annotate_maple_method(dict(row,**bad),src)
        for bad in [src.replace('11','12'),src.replace('dsound','d3d8')]:
            with self.assertRaises(ValueError):
                annotate_maple_method(row,bad)
        annotate_maple_method(row,src)
        self.assertEqual((row['error'],row['browser'],row['blocking']),('FAILED(hr)','audio',False))

    def test_called_location_required(self):
        from io import StringIO
        from tools.api_ledger import generate
        row=dict(project='ReBF2',dll='user32.dll',api='GetCursorPos',calls={'cold':1},
                 owners=[],resolved={},absent={},status='unverified',convention='stdcall',
                 words=1,argument_bits=[32],returns='BOOL',thread='guest',browser='input',
                 error='FALSE',blocking=False,declaration='fixture')
        for candidate in [None,'unknown','user.cpp::nullptr']:
            with self.assertRaisesRegex(ValueError,'unknown called import'):
                generate([dict(row,candidate=candidate)],{},StringIO())
        self.assertEqual(generate([dict(row,candidate='web/boot.mjs')],{},StringIO())[('ReBF2','unverified')],1)

    def test_extended_module_callbacks(self):
        from tools.api_ledger import checked_blocking
        for api in ('LoadLibraryExA','LoadLibraryExW'):
            row=dict(project='ReMaple',dll='kernel32.dll',api=api,calls={},
                     thread='guest',browser='none',error='NULL',blocking=None)
            self.assertEqual(checked_blocking(row,partial=True),'callback: DLL entry')
            with self.assertRaises(ValueError):
                checked_blocking(dict(row,blocking=False),partial=True)

    def test_checked_blocking(self):
        from tools.api_ledger import checked_blocking
        row=dict(project='ReBF2',dll='msvcrt.dll',api='qsort',calls={'cold':1},
                 thread='guest',browser='none',error='none',blocking=None)
        self.assertEqual(checked_blocking(row),'callback: comparator')
        ole=dict(row,project='ReMaple',dll='oleaut32.dll',api='#9',
                 automation_location='generated/oleaut32.cpp',automation_callback='IUnknown reference counting')
        for calls in [{},{'cold':1}]:
            self.assertEqual(checked_blocking(dict(ole,calls=calls)),'callback: IUnknown reference counting')
        for change in [dict(project='ReBF2'),dict(automation_location=''),dict(blocking=False)]:
            with self.assertRaises(ValueError):
                checked_blocking(dict(ole,**change))
        for patch in [dict(blocking=False),dict(api='other'),dict(project='ReMaple'),
                      dict(error='unknown'),dict(thread=''),dict(browser=None)]:
            with self.assertRaises(ValueError):
                checked_blocking(dict(row,**patch))
        self.assertIsNone(checked_blocking(dict(row,calls={})))
        for flag in [True,False]:
            self.assertIs(checked_blocking(dict(row,api='other',blocking=flag)),flag)
        with self.assertRaises(ValueError):
            checked_blocking(dict(row,api='other',blocking=0))

    def test_project_wait_boundaries(self):
        from recompcore.registry import bf_contracts, startup_contracts, annotate_bf_method
        bf=bf_contracts()
        self.assertIsNone(startup_contracts().resolve('user32.dll','UpdateWindow').blocking)
        self.assertIs(bf.resolve('user32.dll','UpdateWindow').blocking,False)
        self.assertIs(bf.resolve('msvcr71.dll','fflush').blocking,True)
        for name in ('fputs','fputc','putc','rewind'):
            self.assertIs(bf.resolve('msvcr71.dll',name).blocking,False)
        for name in ('fgetc','fgets','_wfopen'):
            self.assertIs(bf.resolve('msvcr71.dll',name).blocking,True)
        self.assertIs(bf.resolve('msvcrt.dll','fclose').blocking,True)
        for dll,api,flag in [('idirect3dtexture9','LockRect',True),
                             ('idirect3dvertexbuffer9','Lock',False),
                             ('idirect3ddevice9','Reset',False)]:
            row=dict(project='ReBF2',dll=dll,api=api,returns='HRESULT',
                     convention='stdcall',declaration='MinGW i686 stdcall/5 slot 11')
            annotate_bf_method(row,'web/d3d9.mjs')
            self.assertIs(row['blocking'],flag)

    def test_project_null_override(self):
        from recompcore.registry import annotate_maple_isolated
        row=dict(project='ReMaple',dll='kernel32.dll',api='CreateProcessA',calls={'cold':1},
                 status='stub',isolated='io::create_child_process')
        entry=dict(source='runtime/startup.cpp',handler='create_child_process')
        for bindings in [[],[entry,entry],[dict(entry,handler='other')],[dict(entry,source='other')]]:
            with self.assertRaises(ValueError):
                annotate_maple_isolated(dict(row,project_bindings=bindings))
        row['project_bindings']=[entry]
        annotate_maple_isolated(row)
        self.assertEqual(row['browser'],'filesystem')
        self.assertEqual(row['status'],'stub')

    def test_maple_isolated_metadata(self):
        from recompcore.registry import annotate_maple_isolated
        row=dict(project='ReMaple',dll='user32.dll',api='DialogBoxParamA',calls={'cold':1})
        with self.assertRaises(ValueError):
            annotate_maple_isolated(row)
        row['isolated']='ui::dialog_box'
        for patch in [dict(project='ReBF2'),dict(calls={}),dict(dll='other.dll')]:
            other=dict(row,**patch)
            annotate_maple_isolated(other)
            self.assertNotIn('thread',other)
        annotate_maple_isolated(row)
        self.assertEqual((row['thread'],row['blocking'],row['error']),('guest',True,'-1'))
        row.update(api='CallNextHookEx',isolated='input::next_keyboard_hook_proc')
        annotate_maple_isolated(row)
        self.assertIsNone(row['blocking'])

    def test_maple_tile_waits(self):
        import json
        from pathlib import Path
        from recompcore.registry import annotate_declaration, annotate_maple_method
        from tools.maple_com import check
        root=Path(__file__).resolve().parents[1]
        data=json.loads((root/'docs/baselines/win32-x86.json').read_text())
        methods=check(root/'vendor/recomp-kit',data)
        for name in ['Clear','DrawPrimitiveUP','Present','LockRect','UnlockRect','BeginScene']:
            owner='IDirect3DSurface8' if name.endswith('Rect') else 'IDirect3DDevice8'
            row=dict(project='ReMaple',dll='d3d8.dll',api=owner+'::'+name)
            annotate_declaration(row,data)
            entry=methods['d3d8.dll!'+row['api']].split('::',1)[1]
            annotate_maple_method(row,'build/wasm/generated/s4_d3d8.cpp::'+entry)
            self.assertEqual(row['blocking'],name not in ('UnlockRect','BeginScene'))

    def test_maple_generated_factory(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from tools.maple_com import check
        kit=Path(__file__).resolve().parents[1]/'vendor/recomp-kit'
        key='d3d8.dll!Direct3DCreate8'
        data={key:['IDirect3D8 *',['UINT'],[32]]}
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            (folder/'s4_dsound.cpp').write_text('')
            path=folder/'s4_d3d8.cpp'
            raw=(kit/'dx/d3d8.cpp').read_text()
            path.write_text(raw)
            self.assertTrue(check(kit,data,folder)[key].endswith('::D8_Create'))
            for bad in [raw.replace('1, D8_Create}', '2, D8_Create}'),
                        raw.replace('imports_register(', 'other(')]:
                path.write_text(bad)
                with self.assertRaisesRegex(ValueError,'factory'):
                    check(kit,data,folder)

    def test_maple_generated_dispatch(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools.maple_com import check
        root=Path(__file__).resolve().parents[1]
        kit=root/'vendor/recomp-kit'
        key='dsound.dll!IDirectSoundBuffer::QueryInterface'
        data=json.loads((root/'docs/baselines/win32-x86.json').read_text())
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            (folder/'s4_d3d8.cpp').write_text('')
            path=folder/'s4_dsound.cpp'
            raw=(kit/'dx/dsound.cpp').read_text()
            path.write_text(raw)
            with self.assertRaisesRegex(ValueError,'generated vtable'):
                check(kit,{key:data[key]},folder)
            path.write_text(raw.replace('3, com_QueryInterface','3, buffer_query_interface'))
            self.assertTrue(check(kit,{key:data[key]},folder)[key].endswith('[0]=buffer_query_interface'))
            key='d3d8.dll!IDirect3DTexture8::AddDirtyRect'
            (folder/'s4_d3d8.cpp').write_text((kit/'dx/d3d8.cpp').read_text())
            with self.assertRaisesRegex(ValueError,'dirty rectangle'):
                check(kit,{key:data[key]},folder)

    def test_ambiguous_macro_aliases(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from tools.maple_bindings import isolated_handlers
        import json
        with TemporaryDirectory() as tmp:
            project=Path(tmp)
            kit=project/'tools/vendor/recomp-kit'
            kit.mkdir(parents=True)
            (kit/'crt.cpp').write_text('test')
            candidate=dict(source='tools/vendor/recomp-kit/crt.cpp',handler='length<1>',
                           arguments='ARGC_CDECL',alias_of='msvcr80.dll!strlen')
            for count,target,valid in [(1,'strlen',True),(2,'strlen',False),(1,'strcpy',False)]:
                row=dict(dll='msvcrt.dll',api='strlen',convention='cdecl',status='unverified',
                         calls={'cold':1},project='ReMaple',project_bindings=[dict(alias_of='msvcr80.dll!'+target)])
                reply=json.dumps({'msvcrt.dll!strlen':[candidate]*count})
                with patch('tools.maple_bindings.subprocess.check_output',return_value=reply):
                    isolated_handlers([row],project,kit)
                self.assertEqual('checked_handler' in row,valid)

    def test_bf_parity_provenance(self):
        from tools.api_ledger import attach_parity,attach_stacks,classify
        from tools.boot_evidence import REFERENCE
        key='MSVCR71.dll!strlen'
        probe=dict(wasm='a'*64,audited={},calls={key:4})
        fixture=dict(wasm=probe['wasm'],trace='b'*64,counts={key:1})
        row=dict(project='ReBF2',dll='msvcr71.dll',api='strlen',candidate='web/boot.mjs')
        for change in (dict(wasm='c'*64),dict(counts={key:0}),dict(trace='x')):
            with self.assertRaises(ValueError):
                attach_parity([row],probe,dict(fixture,**change),{},{})
        sleep='kernel32.dll!Sleep'
        kernel=dict(row,dll='kernel32.dll',api='Sleep',convention='stdcall',words=1)
        fixture['kernel']=dict(wasm=probe['wasm'],trace='d'*64,counts={sleep:2},words={sleep:1})
        with self.assertRaisesRegex(ValueError,'invalid kernel case'):
            attach_parity([dict(row),dict(kernel,words=2)],probe,fixture,{},{})
        name='msvcr71.dll!ldexp'
        crt=dict(row,api='ldexp',convention='cdecl',words=3)
        fixture['crt']=dict(wasm=probe['wasm'],trace='c'*64,counts={name:2},words={name:3})
        for change in (dict(words=2),dict(convention='stdcall')):
            with self.assertRaisesRegex(ValueError,'invalid crt case'):
                attach_parity([dict(row),dict(kernel),dict(crt,**change)],probe,fixture,{},{})
        play='bf2openal.dll!alSourcePlay'
        audio=dict(row,dll='bf2openal.dll',api='alSourcePlay',candidate='web/audio.mjs',
                   convention='cdecl',words=1,calls={'oman-cold':1})
        fixture['audio']=dict(wasm=probe['wasm'],trace='e'*64,counts={play:1},words={play:1})
        for change in (dict(words=2),dict(calls={}),dict(candidate='web/boot.mjs')):
            with self.assertRaisesRegex(ValueError,'invalid audio case'):
                attach_parity([dict(row),dict(kernel),dict(crt),dict(audio,**change)],probe,fixture,{},{})
        peek='user32.dll!PeekMessageA'
        user=dict(row,dll='user32.dll',api='PeekMessageA',convention='stdcall',words=5)
        fixture['user']=dict(wasm=probe['wasm'],trace='f'*64,counts={peek:2},words={peek:5})
        with self.assertRaisesRegex(ValueError,'invalid user case'):
            attach_parity([dict(row),dict(kernel),dict(crt),dict(audio),dict(user,words=4)],probe,fixture,{},{})
        select='ws2_32.dll!select'
        socket=dict(row,dll='ws2_32.dll',api='select',candidate='web/offline.mjs',convention='stdcall',words=5)
        fixture['winsock']=dict(wasm=probe['wasm'],trace='1'*64,counts={select:2},words={select:5})
        with self.assertRaisesRegex(ValueError,'invalid winsock case'):
            attach_parity([dict(r) for r in (row,kernel,crt,audio,user)]+[dict(socket,words=4)],probe,fixture,{},{})
        inflate='zlib122.dll!inflate'
        codec=dict(row,dll='zlib122.dll',api='inflate',candidate='web/codec.mjs',convention='cdecl',words=2)
        fixture['codec']=dict(wasm=probe['wasm'],trace='2'*64,counts={inflate:1},words={inflate:2})
        with self.assertRaisesRegex(ValueError,'invalid codec case'):
            attach_parity([dict(r) for r in (row,kernel,crt,audio,user,socket)]+[dict(codec,convention='stdcall')],probe,fixture,{},{})
        guid='ole32.dll!StringFromGUID2'
        system=dict(row,dll='ole32.dll',api='StringFromGUID2',candidate='web/boot.mjs',convention='stdcall',words=3)
        fixture['system']=dict(wasm=probe['wasm'],trace='3'*64,counts={guid:1},words={guid:3})
        cases=[row,kernel,crt,audio,user,socket,codec]
        with self.assertRaisesRegex(ValueError,'invalid system case'):
            attach_parity([dict(r) for r in cases]+[dict(system,candidate='web/input.mjs')],probe,fixture,{},{})
        cases.append(system)
        vector='novinthfx.dll!??0Vect3@NovintHFX@@QAE@ABN00@Z'
        bink='binkw32.dll!_BinkSetSoundSystem@8'
        ctor=dict(row,dll='novinthfx.dll',api=vector.split('!')[1],convention='thiscall',words=3)
        stub=dict(row,dll='binkw32.dll',api=bink.split('!')[1],convention='stdcall',words=2,
                  status='candidate',absent={},resolved={},calls={})
        fixture['optional']=dict(wasm=probe['wasm'],trace='4'*64,counts={vector:1,bink:1},words={vector:3,bink:2})
        with self.assertRaisesRegex(ValueError,'invalid optional case'):
            attach_parity([dict(r) for r in cases]+[dict(ctor,convention='cdecl'),stub],probe,fixture,{},{})
        with self.assertRaisesRegex(ValueError,'invalid optional case'):
            attach_parity([dict(r) for r in cases+[ctor,stub]],probe,fixture,{},{})
        fixture['optional']['counts'][bink]=2
        attach_parity(cases+[ctor,stub],probe,fixture,{},{})
        self.assertIn('optional_dispatch.mjs',ctor['isolated'])
        self.assertEqual(classify(stub,{}),('partial','isolated optional_dispatch.mjs (2)'))
        self.assertIn('system_dispatch.mjs',system['isolated'])
        self.assertIn('codec_dispatch.mjs',codec['isolated'])
        self.assertIn('winsock_dispatch.mjs',socket['isolated'])
        self.assertIn('user_dispatch.mjs',user['isolated'])
        self.assertIn('audio_dispatch.mjs',audio['isolated'])
        self.assertIn('crt_dispatch.mjs',crt['isolated'])
        self.assertIn('kernel_dispatch.mjs',kernel['isolated'])
        self.assertIn('import_parity.mjs',row['isolated'])
        probe['audited']={key:4}
        evidence=dict(wasm=probe['wasm'],reference=REFERENCE,trace=fixture['trace'],
                      checked={key:2},deferred={key:1},resumed={key:1})
        with self.assertRaisesRegex(ValueError,'incomplete per-call'):
            attach_stacks([row],probe,evidence)
        with self.assertRaisesRegex(ValueError,'invalid parity'):
            attach_parity([row],probe,fixture,{},{})


class SystemDispatchEvidence(unittest.TestCase):
    def test_offline_bink_calls(self):
        from tools.api_ledger import attach_dispatch,BINK_ISOLATED,OPTIONAL_SCOPE
        probe=dict(wasm='a'*64,audited={})
        self.assertEqual(len(BINK_ISOLATED),7)
        for key,minimum in BINK_ISOLATED.items():
            dll,api=key.split('!')
            words=int(api.split('@')[1])//4
            row=dict(project='ReBF2',dll=dll,api=api,candidate='web/boot.mjs',calls={},
                     convention='stdcall',words=words)
            sample=dict(wasm=probe['wasm'],counts={key:minimum-1},words={key:words},trace='b'*64)
            args=({key:row},probe,dict(optional=sample),'optional',OPTIONAL_SCOPE)
            with self.assertRaisesRegex(ValueError,'invalid optional case'):
                attach_dispatch(*args)
            sample['counts'][key]=minimum
            attach_dispatch(*args)
            self.assertIn('optional_dispatch.mjs',row['isolated'])
            self.assertIn('GetError',row['scope'])
            self.assertFalse(row['calls'])

    def test_priority_coverage(self):
        from tools.api_ledger import attach_dispatch
        for api in ('SetPriorityClass','SetThreadPriority'):
            key='kernel32.dll!'+api
            row=dict(project='ReBF2',dll='kernel32.dll',api=api,candidate='web/boot.mjs',
                     calls={},convention='stdcall',words=2)
            probe=dict(wasm='a'*64,audited={})
            sample=dict(wasm=probe['wasm'],counts={key:1},words={key:2},trace='b'*64)
            args=({key:row},probe,dict(kernel=sample),'kernel',{api:'Guest priority.'})
            with self.assertRaisesRegex(ValueError,'invalid kernel case'):
                attach_dispatch(*args)
            sample['counts'][key]=13
            attach_dispatch(*args)
            self.assertEqual(row['isolated'],'kernel_dispatch.mjs (13)')


    def test_observed_scopes(self):
        from tools.api_ledger import check_observed_scopes,attach_dispatch
        row=dict(project='ReBF2',dll='kernel32.dll',api='ReadFile',calls={'node-startup':1},
                 candidate='web/boot.mjs',convention='stdcall',words=5)
        check_observed_scopes([dict(row,calls={})],{})
        for missing in [row,dict(row,scope='  ')]:
            with self.assertRaisesRegex(ValueError,'missing observed test scope'):
                check_observed_scopes([missing],{})
        key='kernel32.dll!ReadFile'
        probe=dict(wasm='a'*64,audited={key:1})
        fixture=dict(kernel=dict(wasm=probe['wasm'],trace='b'*64,counts={key:3},words={key:5}))
        with self.assertRaisesRegex(ValueError,'invalid kernel case'):
            attach_dispatch({key:row},probe,fixture,'kernel',{})
        attach_dispatch({key:row},probe,fixture,'kernel',{'ReadFile':'Short read.'})
        self.assertEqual(row['scope'],'kernel_dispatch.mjs (3) Short read.')
        self.assertNotIn('isolated',row)
        row.update(status='candidate',resolved={},absent={})
        check_observed_scopes([row],{('ReBF2','kernel32.dll','ReadFile'):1})
        check_observed_scopes([dict(row,isolated='kernel_dispatch.mjs')],{})
        for patch in [{},dict(abi_only='stdcall'),dict(status='conflict'),dict(status='stub')]:
            with self.assertRaisesRegex(ValueError,'missing observed behavior evidence'):
                check_observed_scopes([dict(row,**patch)],{})

    def test_dxdiag_dispatch_binding(self):
        from tools.api_ledger import attach_dispatch,SYSTEM_SCOPE
        key='idxdiagcontainer!GetProp'
        probe=dict(wasm='a'*64,audited={'IDxDiagContainer!GetProp':30})
        fixture=dict(system=dict(wasm=probe['wasm'],trace='b'*64,counts={key:4},words={key:3}))
        row=dict(dll='idxdiagcontainer',api='GetProp',candidate='web/d3d9.mjs',convention='stdcall',words=3)
        for delta in [dict(candidate='web/boot.mjs'),dict(words=2),dict(convention='cdecl')]:
            with self.assertRaisesRegex(ValueError,'invalid system case'):
                attach_dispatch({key:dict(row,**delta)},probe,fixture,'system',SYSTEM_SCOPE)
        attach_dispatch({key:row},probe,fixture,'system',SYSTEM_SCOPE)
        self.assertIn('system_dispatch.mjs (4)',row['scope'])
        self.assertNotIn('isolated',row)


class GeneratedAutomation(unittest.TestCase):
    def test_table(self):
        from tools.api_matrix import automation_bindings
        from dataclasses import replace
        dll='oleaut32.dll'
        def entry(name):
            return Contract('stdcall',2 if name=='SetErrorInfo' else 1,'oleaut32.cpp::o_'+name)
        base={(dll,'VariantClear'):entry('VariantClear')}
        names=('SysAllocString','SafeArrayDestroy','CreateErrorInfo','SetErrorInfo')
        table={**base,**{(dll,n):entry(n) for n in names}}
        source=''.join('void o_'+n+'(X86 *c) {}' for n in names)
        startup=' || '.join('api == "'+n+'"' for n in names)
        kit=Registry(base)
        automation_bindings(kit,table,source,startup)
        self.assertEqual(kit,table)
        for key in table:
            changed=dict(table)
            changed[key]=replace(changed[key],words=3)
            with self.assertRaises(ValueError):
                automation_bindings(Registry(base),changed,source,startup)
        for text,policy in [(source+source,startup),('',startup),(source,'')]:
            with self.assertRaises(ValueError):
                automation_bindings(Registry(base),table,text,policy)

    def test_uncalled_partial_requires_reviewed_contract(self):
        from io import StringIO
        from tools.api_ledger import generate
        from recompcore.registry import annotate_maple_isolated
        row=dict(project='ReMaple',dll='kernel32.dll',api='GetLocaleInfoW',calls={},
                 owners=[],resolved={},absent={},status='unverified',convention='stdcall',
                 words=4,argument_bits=[32]*4,returns='int',declaration='fixture',
                 isolated='nls::locale_wide',scope='English profiles',candidate='runtime/nls.cpp')
        annotate_maple_isolated(row,partial=True)
        self.assertEqual((row['error'],row['browser'],row['blocking']),('zero','none',False))
        self.assertEqual(generate([row],{},StringIO())[('ReMaple','partial')],1)
        self.assertFalse(row['calls'])
        for patch in (dict(words=3),dict(declaration=''),dict(thread=''),dict(blocking=None),
                      dict(browser='unknown'),dict(error=''),dict(candidate=''),dict(scope=' ')):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                generate([dict(row,**patch)],{},StringIO())

    def test_guest_wait_profiles(self):
        from recompcore.registry import bf_contracts,annotate_maple_isolated
        from tools.api_ledger import checked_blocking
        table=bf_contracts()
        for name in ('MoveFileW','CopyFileW','DeleteFileA'):
            self.assertIs(table['kernel32.dll',name].blocking,True)
        for name in ('FindNextFileA','CreateDirectoryA','CreateFileA'):
            self.assertIs(table['kernel32.dll',name].blocking,False)
        row=dict(project='ReMaple',dll='msvcrt.dll',api='__CxxFrameHandler',
                 calls={},isolated='ui::frame_handler3')
        annotate_maple_isolated(row,partial=True)
        self.assertEqual(checked_blocking(row,partial=True),'callback: unwind or catch handler')

    def test_readonly_import_bindings(self):
        from tools.api_ledger import READONLY_BINDINGS,attach_readonly_contracts
        rows=[]
        for name,(n,fn) in READONLY_BINDINGS.items():
            binding=dict(source='runtime/startup.cpp',arguments=str(n),handler=fn)
            rows.append(dict(project='ReMaple',dll='winmm.dll' if name.startswith('mmio') else 'kernel32.dll',
                             api=name,convention='stdcall',words=n,argument_bits=[32]*n,
                             project_bindings=[binding],isolated='io::'+fn,scope='read-only'))
        attach_readonly_contracts(rows)
        self.assertEqual(len(rows),16)
        for row in rows:
            header='readonly_mmio' if row['dll']=='winmm.dll' else 'readonly_files'
            self.assertIn(header+'.hpp::',row['file_location'])
        for change in (dict(duplicate=True),dict(words=3),dict(abi_only='other'),dict(project_bindings=[]),
                       dict(isolated='io::wrong'),dict(convention='cdecl'),dict(argument_bits=[64])):
            with self.assertRaisesRegex(ValueError,'invalid read-only'):
                attach_readonly_contracts([dict(rows[0],**change),*rows[1:]])
        with self.assertRaisesRegex(ValueError,'missing read-only'):
            attach_readonly_contracts(rows[1:])

    def test_media_entry_contracts(self):
        from tools.api_ledger import MEDIA_ENTRIES,attach_media_entries,checked_blocking
        from recompcore.registry import annotate_maple_isolated
        rows=[]
        for (dll,api),(source,fn,n,_) in MEDIA_ENTRIES.items():
            entry=dict(source=source,handler=fn,arguments=str(n))
            rows.append(dict(project='ReMaple',dll=dll,api=api,words=n,argument_bits=[32]*n,
                             convention='stdcall',project_bindings=[entry],calls={}))
        attach_media_entries(rows)
        self.assertEqual(len(rows),9)
        font=next(row for row in rows if row['api']=='CreateFontA')
        font['status']='stub'
        with self.assertRaisesRegex(ValueError,'unverified null shim'):
            annotate_maple_isolated(dict(font,project_bindings=[dict(font['project_bindings'][0],source='runtime/startup.cpp')]),partial=True)
        for row in rows:
            annotate_maple_isolated(row,partial=True)
            wait=checked_blocking(row,partial=True)
            if row['api'] in ('acmDriverEnum','acmDriverAddA','acmFormatEnumA','DirectSoundEnumerateA'):
                self.assertTrue(wait.startswith('callback: '))
            else:
                self.assertIs(wait,False)
        for patch in (dict(project_bindings=[]),dict(duplicate=True),dict(convention='cdecl'),
                      dict(words=1),dict(abi_only='negative'),dict(argument_bits=[64])):
            with self.assertRaisesRegex(ValueError,'unexpected media'):
                attach_media_entries([dict(rows[0],**patch),*rows[1:]])
        with self.assertRaisesRegex(ValueError,'missing media'):
            attach_media_entries(rows[:-1])
