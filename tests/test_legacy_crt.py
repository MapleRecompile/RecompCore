import json
import unittest

from tools.legacy_crt import FILE,annotate,parse


class LegacyCRT(unittest.TestCase):
    def test_decoration(self):
        spec='@ stdcall fn(ptr ptr)'
        symbols={('I','__imp__fn@8'),('T','_fn@8')}
        self.assertEqual(parse('fn',spec,symbols)['words'],2)
        for bad in [spec.replace('ptr ptr','ptr'),spec+'\n'+spec,spec.replace('ptr','double')]:
            with self.assertRaises(ValueError):
                parse('fn',bad,symbols)

    def test_data(self):
        entry=parse('obj','@ extern -arch=i386 obj',{('I','__imp__obj')})
        row=dict(dll='a',api='obj',owners=['client'])
        annotate([row],{'a!obj':entry})
        self.assertIn('data export',row['declaration'])
        with self.assertRaises(ValueError):
            annotate([dict(row,convention='cdecl')],{'a!obj':entry})

    def test_incomplete(self):
        report=json.loads(FILE.read_text())
        item=report['msvcr71.dll!swprintf']
        self.assertIsNone(item['words'])
        self.assertEqual(item['argument_bits'],[32,32])
        self.assertEqual(report['msvcr71.dll!__crtCompareStringA'],dict(convention='cdecl'))
        with self.assertRaises(ValueError):
            annotate([dict(dll='msvcr71.dll',api='swprintf',owners=['x'],words=2)],report)
