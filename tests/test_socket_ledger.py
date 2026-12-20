import unittest
from tools.api_ledger import SOCKET_ROUTES, attach_socket_routes


class SocketLedger(unittest.TestCase):
    def setUp(self):
        self.rows=[]
        self.scopes={}
        for api,(n,handler) in SOCKET_ROUTES.items():
            self.scopes[handler]=['network','test']
            binding=dict(handler=handler,arguments=str(n),source='backends/network/winsock.cpp')
            self.rows.append(dict(api=api,dll='ws2_32.dll',project='ReMaple',words=n,
                                  project_bindings=[binding],argument_bits=[32]*n,convention='stdcall'))

    def test_routes(self):
        attach_socket_routes(self.rows,self.scopes,{'network':True})
        self.assertEqual(len(self.rows),15)
        self.assertEqual({r['api'] for r in self.rows if r['blocking']},
                         {'WSAWaitForMultipleEvents','WSAGetOverlappedResult'})
        for row in self.rows:
            self.assertIn('guest_sockets.hpp',row['socket_location'])
            self.assertEqual(row['isolated'],'network::'+row['project_bindings'][0]['handler'])

    def test_drift(self):
        for patch in (dict(duplicate=True),dict(project_bindings=[]),dict(words=self.rows[0]["words"]+1),dict(status='conflict'),
                      dict(argument_bits=[64]),dict(project='ReBF2'),dict(convention='cdecl')):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                attach_socket_routes([dict(self.rows[0],**patch),*self.rows[1:]],self.scopes,{'network':True})
        with self.assertRaises(ValueError):
            attach_socket_routes(self.rows,self.scopes,{})
        with self.assertRaises(ValueError):
            attach_socket_routes(self.rows,{},dict(network=True))
        with self.assertRaises(ValueError):
            attach_socket_routes(self.rows+self.rows[:1],self.scopes,dict(network=True))
