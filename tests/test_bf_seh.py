import unittest
from recompcore.registry import bf_contracts,annotate
from tools.api_ledger import checked_blocking
from tools.bf_seh import attach,SCOPE,SET


class ExceptionContracts(unittest.TestCase):
    def setUp(self):
        contracts=bf_contracts()
        self.rows=[]
        methods={}
        for key,(words,count,scope) in SCOPE.items():
            dll,api=key.split('!')
            row=dict(project='ReBF2',dll=dll,api=api,owners=['fixture'],calls={},
                     candidate='web/boot.mjs',declaration='test')
            annotate(row,contracts)
            if key==SET:
                row['isolated']='kernel_dispatch.mjs (2)'
            self.rows.append(row)
            methods[key]=dict(words=words,count=count)
        self.sample=dict(wasm='fixture',methods=methods,trace='1'*64)

    def test_metadata(self):
        attach(self.rows,self.sample,'fixture')
        for row in self.rows:
            self.assertIn('seh_dispatch.mjs',row['isolated'])
            if row['api']=='__CxxFrameHandler':
                self.assertIn('FuncInfo=EAX',row['declaration'])
            if row['api']!='SetUnhandledExceptionFilter':
                self.assertTrue(checked_blocking(row,partial=True).startswith('callback:'))

    def test_drift(self):
        for patch in [dict(words=9),dict(duplicate=True),dict(status='conflict'),
                      dict(owners=[]),dict(candidate=None),dict(convention='thiscall')]:
            with self.assertRaises(ValueError):
                attach([dict(row,**patch) for row in self.rows],self.sample,'fixture')
        with self.assertRaises(ValueError):
            attach(self.rows,self.sample,'wrong')
        self.sample['methods'][SET]['count']=0
        with self.assertRaises(ValueError):
            attach(self.rows,self.sample,'fixture')


class MapleExceptionFilters(unittest.TestCase):
    def test_callback_routes(self):
        from tools.api_ledger import attach_exception_filter
        for dll,api,name,n in [('kernel32.dll','SetUnhandledExceptionFilter','exchange',1),
                               ('kernel32.dll','UnhandledExceptionFilter','unhandled',1),
                               ('msvcr71.dll','__CppXcptFilter','cpp',2)]:
            entry=dict(source='runtime/startup.cpp',handler='guest_filters::'+name,
                       arguments='ARGC_CDECL' if n==2 else '1')
            row=dict(project='ReMaple',dll=dll,api=api,convention='cdecl' if n==2 else 'stdcall',
                     words=n,argument_bits=[32]*n,project_bindings=[entry])
            self.assertTrue(attach_exception_filter(row,{'seh'}))
            self.assertEqual(checked_blocking(row,partial=True),
                             False if name=='exchange' else 'callback: top-level filter')
            for patch in (dict(words=n+1),dict(status='conflict'),dict(project_bindings=[entry,entry]),
                          dict(project_bindings=[dict(entry,arguments='0')])):
                with self.assertRaises(ValueError):
                    attach_exception_filter(dict(row,**patch),{'seh'})
            with self.assertRaises(ValueError):
                attach_exception_filter(row,{})
