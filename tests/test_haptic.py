import copy
import json
import unittest
from pathlib import Path

from tools.haptic import attach,inventory,rejected_methods
from tools.msvc_signatures import signature,extended

ROOT=Path(__file__).resolve().parents[1]/'docs/baselines'


class HapticContracts(unittest.TestCase):
    def setUp(self):
        fixture=json.loads((ROOT/'bf-import-parity.json').read_text())
        table=json.loads((ROOT/'msvc-imports.json').read_text())
        self.sample=fixture['haptic']
        self.wasm=fixture['wasm']
        self.rows=[]
        for name in sorted(inventory()):
            spec=signature(name,table[name]) or extended(name,table[name])
            cc,bits,result=spec[:3]
            self.rows.append(dict(project='ReBF2',dll='novinthfx.dll',api=name,
                owners=['BF2.exe'],convention=cc,argument_bits=bits,words=sum(bits)//32,
                returns=result,declaration='llvm-undname i686'))

    def test_methods(self):
        attach(self.rows,self.sample,self.wasm)
        self.assertEqual(len(self.rows),67)
        self.assertEqual(len(rejected_methods()),37)
        for row in self.rows:
            self.assertEqual('XOR AL' in row['scope'],row['api'] in rejected_methods())
            self.assertIn('haptic_dispatch',row['isolated'])

    def test_drift(self):
        for field,value in [('words',4),('owners',[]),('convention','cdecl'),('duplicate',True)]:
            rows=copy.deepcopy(self.rows)
            rows[0][field]=value
            with self.assertRaises(ValueError):
                attach(rows,self.sample,self.wasm)
        self.sample['reject'][0]=self.rows[0]['api']
        with self.assertRaises(ValueError):
            attach(self.rows,self.sample,self.wasm)

    def test_parameter_objects(self):
        from tools.haptic import object_methods,attach_objects
        fixture=json.loads((ROOT/'bf-import-parity.json').read_text())
        table=json.loads((ROOT/'msvc-imports.json').read_text())
        report=fixture['haptic_objects']
        rows=[]
        for name in object_methods():
            cc,bits,result=signature(name,table[name])
            rows.append(dict(project='ReBF2',dll='novinthfx.dll',owners=['fixture'],api=name,
                             convention=cc,words=sum(bits)//32,argument_bits=bits,returns=result,
                             declaration='llvm-undname i686'))
        attach_objects(copy.deepcopy(rows),report,self.wasm)
        for field,value in [('layouts',''),('trace',''),('methods',{})]:
            with self.assertRaises(ValueError):
                attach_objects(copy.deepcopy(rows),dict(report,**{field:value}),self.wasm)
        rows[-1]['argument_bits']=[32]
        with self.assertRaises(ValueError):
            attach_objects(rows,report,self.wasm)

    def test_device_contracts(self):
        from tools.haptic import attach_devices
        fixture=json.loads((ROOT/'bf-import-parity.json').read_text())
        report=fixture['haptic_devices']
        table=json.loads((ROOT/'msvc-imports.json').read_text())
        rows=[dict(api='Haptics',project='ReBF2',dll='novinthfx.dll',owners=['BF2.exe'],
                   declaration='i386 PE data export (non-executable section)')]
        for name in report['methods']:
            cc,bits,result=signature(name,table[name])
            row=dict(project='ReBF2',dll='novinthfx.dll',owners=['BF2.exe'],api=name,
                     convention=cc,words=sum(bits)//32,argument_bits=bits,returns=result,
                     declaration='llvm-undname i686')
            if name.startswith('?AttachApplication'):
                row['abi_only']='optional_dispatch.mjs (1)'
            rows.append(row)
        from tools.api_ledger import check_called_shape
        checked=copy.deepcopy(rows)
        attach_devices(checked,report,self.wasm)
        check_called_shape(checked[0],partial=True)
        for key,value in [('calls',{'node-startup':1}),('words',0),('candidate','web/boot.mjs')]:
            with self.assertRaises(ValueError):
                check_called_shape(dict(checked[0],**{key:value}),partial=True)
        for field,value in [('sites',[]),('trace',''),('methods',{})]:
            with self.assertRaises(ValueError):
                attach_devices(copy.deepcopy(rows),dict(report,**{field:value}),self.wasm)
        rows[0]['convention']='thiscall'
        with self.assertRaises(ValueError):
            attach_devices(rows,report,self.wasm)
