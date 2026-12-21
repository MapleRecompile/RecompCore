import unittest
from tools.api_ledger import attach_guest_debug, check_inventory


class Inventory(unittest.TestCase):
    def setUp(self):
        self.sample=dict(wasm='a'*64,trace='b'*64,queries=5,outputs=4,events=2)
        self.fixture=dict(wasm=self.sample['wasm'],guest_debug=self.sample)
        self.rows=[
            dict(project='ReBF2',dll='kernel32.dll',api=api,status='implemented',
                 candidate='web/boot.mjs',convention='stdcall',calls={},absent={},resolved={},
                 words=n,argument_bits=[32]*n,**{prior:'kernel_dispatch.mjs (1)'})
            for api,n,prior in [('IsDebuggerPresent',0,'abi_only'),('OutputDebugStringA',1,'isolated')]]

    def test_pair(self):
        with self.assertRaises(ValueError):check_inventory(self.rows,{})
        attach_guest_debug(self.rows,self.fixture)
        check_inventory(self.rows,{})
        self.rows[0]['status']='conflict'
        with self.assertRaises(ValueError):check_inventory(self.rows,{})

    def test_drift(self):
        for change in (dict(events=0),dict(wasm='c'*64),dict(trace='')):
            with self.assertRaises(ValueError):
                attach_guest_debug(self.rows,dict(self.fixture,guest_debug=dict(self.sample,**change)))
        with self.assertRaises(ValueError):attach_guest_debug([self.rows[0].copy()],self.fixture)
        self.rows[0]['argument_bits']=[32]
        with self.assertRaises(ValueError):attach_guest_debug(self.rows,self.fixture)

    def test_optional_probe_only(self):
        probe=dict(project='ReMaple',dll='kernel32.dll',api='FlsAlloc',status='missing',
                   absent={'chrome-offline':3},calls={},resolved={})
        check_inventory([probe],{})
        for change in (dict(project='ReBF2'),dict(api='TlsAlloc'),dict(absent={},status='stub')):
            with self.assertRaises(ValueError):check_inventory([dict(probe,**change)],{})
