import unittest

from tools.api_ledger import check_called_shape,classify,checked_blocking
from tools.api_matrix import maple_stack_binding
from tools.maple_crt import CASES,DTOR,attach


class LegacyCRT(unittest.TestCase):
    def setUp(self):
        self.rows=[]
        for (dll,name),(handler,n,result,_,_) in CASES.items():
            method=name==DTOR
            binding=dict(source='runtime/startup.cpp',handler='guest_crt::'+handler,
                         arguments='0' if method else 'ARGC_CDECL')
            self.rows.append(dict(project='ReMaple',dll=dll,api=name,owners=['test.dll'],calls={},absent={},
                                  resolved={},project_bindings=[binding],status='unverified',declaration='i386',
                                  convention='thiscall' if method else 'cdecl',words=n,argument_bits=[32]*n,
                                  returns=None if name in ('_purecall','_callnewh','__security_error_handler') else result))

    def test_contract(self):
        attach(self.rows,{'legacy':True})
        self.assertEqual(len(self.rows),10)
        for row in self.rows:
            check_called_shape(row,partial=True)
            self.assertEqual(classify(row,{})[0],'partial')
            if row['api']=='_callnewh':
                self.assertEqual(checked_blocking(row,partial=True),'callback: new handler')
            if row['api']=='__security_error_handler':
                self.assertEqual((row['returns'],row['words'],row['error']),('void',2,'guest exit'))
            if row['api']==DTOR:
                binding=row['project_bindings'][0]
                key=row['dll'],DTOR
                header='#include "guest_crt.hpp"'
                self.assertEqual(maple_stack_binding(key,binding,header),('thiscall',0))
                with self.assertRaises(ValueError):
                    maple_stack_binding(key,dict(binding,arguments='1'),header)

    def test_drift(self):
        for patch in (dict(convention='stdcall'),dict(project_bindings=[]),dict(calls={'scene':1}),
                      dict(argument_bits=[32]),dict(status='conflict'),dict(words=3),dict(duplicate=True)):
            self.setUp()
            self.rows[0].update(patch)
            with self.assertRaises(ValueError):
                attach(self.rows,{'legacy':True})

    def test_nomemory(self):
        from tools.maple_crt import attach_nomemory
        row=dict(project='ReMaple',dll='msvcp71.dll',api='?_Nomemory@std@@YAXXZ',calls={},
                 owners=['WzFlashRenderer.dll'],convention='cdecl',words=0,argument_bits=[],
                 declaration='llvm-undname i686 cdecl/0',returns='void')
        suites=dict(legacy=True,nomemory=True,unwind=True)
        for suite in suites:
            with self.assertRaises(ValueError):
                attach_nomemory([row],dict(suites,**{suite:False}))
        for patch in (dict(words=1),dict(owners=[]),dict(project_bindings=[{}]),dict(duplicate=True)):
            with self.assertRaises(ValueError):
                attach_nomemory([dict(row,**patch)],suites)
        attach_nomemory([row],suites)
        check_called_shape(row,partial=True)
        self.assertEqual(checked_blocking(row,partial=True),'callback: cleanup or catch handler')

    def test_evidence(self):
        with self.assertRaises(ValueError):
            attach(self.rows,{})
        with self.assertRaises(ValueError):
            attach(self.rows[:-1],{'legacy':True})
