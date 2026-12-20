import json
from pathlib import Path
import struct
import unittest

from tools import guest_exports,guest_stack,maple_flash
from tools.api_ledger import check_called_shape,checked_blocking,classify


class FlashExports(unittest.TestCase):
    def setUp(self):
        self.report=json.loads((Path(__file__).resolve().parents[1]/'docs/baselines/maple-flash.json').read_text())
        dll=maple_flash.DLL.lower()
        self.rows=[dict(project='ReMaple',dll=dll,api=api,owners=[],calls={},absent={},resolved={'scene':1},
                        status='unverified') for api in maple_flash.SLOTS]
        guest_exports.annotate(self.rows,{'ReMaple':{dll:dict.fromkeys(maple_flash.SLOTS,1)}})
        for row in self.rows:
            n=maple_flash.SLOTS[row['api']][0]
            guest_stack.attach(row,dict(pop=0,ebp_reads=list(range(8,8+n*4,4)),entry='558bec'))

    def test_shapes(self):
        maple_flash.attach(self.rows,self.report)
        self.assertEqual([r['words'] for r in self.rows],[1,1,3,0,0])
        for row in self.rows:
            check_called_shape(row,partial=True)
            self.assertEqual(classify(row,{})[0],'partial')
            self.assertEqual(bool(checked_blocking(row,partial=True)),row['api'] in maple_flash.CALLBACKS)
            self.assertFalse(row['calls'])

    def test_binding_changes(self):
        for change in (dict(convention='stdcall'),dict(words=2),dict(guest_export='wrong'),dict(resolved={}),
                       dict(project_bindings=[{}]),dict(calls={'scene':1}),dict(status='conflict')):
            self.setUp()
            self.rows[0].update(change)
            with self.assertRaises(ValueError):
                maple_flash.attach(self.rows,self.report)

    def test_incomplete(self):
        with self.assertRaises(ValueError):
            maple_flash.attach(self.rows[:-1],self.report)
        self.setUp()
        self.report['results']['RenderFlash']['calls']-=1
        with self.assertRaises(ValueError):
            maple_flash.attach(self.rows,self.report)

    def test_caller_cleanup_and_slot_order(self):
        image=bytearray(0x8000)
        for i,(name,(_,offset,code)) in enumerate(maple_flash.SLOTS.items(),1):
            pos=0x7b94+16*(i-1)
            image[32*i:32*i+len(name)]=name.encode()
            image[pos-1:pos+13]=b'\x68'+struct.pack('<I',32*i)+bytes.fromhex('ff36ffd785c08946')+bytes([4*i])
            if offset:image[offset:offset+len(code)//2]=bytes.fromhex(code)
        maple_flash.check_slots(image,0)
        for index in (0x7b94,0x7ba4+12,0x7ce7):
            changed=image.copy()
            changed[index]^=1
            with self.assertRaises(ValueError):
                maple_flash.check_slots(changed,0)
