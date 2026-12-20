import unittest
from tools.maple_stacks import attach,summarize


class OfflineStacks(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(project='ReMaple',dll='test.dll',api=api,convention=cc,words=n,
                        calls={'chrome-offline':count}) for api,cc,n,count in [
            ('A','stdcall',2,3),('B','cdecl',None,1),('C','thiscall',0,1)]]
        self.data=dict(reference='a'*64,wasm='b'*64,
                       counts=['S8_API Test.dll!A 3','S8_API Test.dll!B 1','S8_API Test.dll!C 1'],
                       stacks=['S11_STACK Test.dll!A 2 2 2 12 0 0 0',
                               'S11_STACK Test.dll!A 2 1 1 12 0 0 0',
                               'S11_STACK Test.dll!B 255 1 1 4 0 0 0',
                               'S11_STACK Test.dll!C 0 1 1 4 0 0 0'])

    def test_slots(self):
        attach(self.rows,summarize(self.data))
        self.assertEqual([r['checked'] for r in self.rows],[3,1,1])

    def test_unbalanced(self):
        for fields in ('2 2 2 8 0 0 0','254 2 2 4 0 0 0','2 2 2 12 1 0 0',
                       '2 2 2 12 0 1 0','2 2 2 12 0 0 1','2 1 2 12 0 0 0',
                       '2 1 1 12 0 0 0','1 2 2 8 0 0 0'):
            self.data['stacks'][0]='S11_STACK Test.dll!A '+fields
            with self.assertRaises(ValueError):
                summarize(self.data)

    def test_registry(self):
        for values in ([1,3,3,8],[2,3,3,4],[2,4,4,12],[2,3,True,12]):
            report=summarize(self.data)
            report['slots']['Test.dll!A']=values
            with self.assertRaises(ValueError):
                attach(self.rows,report)

    def test_unexpected_nonreturn(self):
        report=summarize(self.data)
        report['slots']['Test.dll!C']=[0,1,0,0]
        with self.assertRaisesRegex(ValueError,'non-returning'):
            attach(self.rows,report)

    def test_missing(self):
        report=summarize(self.data)
        del report['slots']['Test.dll!A']
        with self.assertRaises(ValueError):
            attach(self.rows,report)
