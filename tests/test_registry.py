import unittest
from recompcore.registry import Contract, Registry
from tools.api_matrix import inventory


class RegistryTests(unittest.TestCase):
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
