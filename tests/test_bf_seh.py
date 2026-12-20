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
