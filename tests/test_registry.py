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
