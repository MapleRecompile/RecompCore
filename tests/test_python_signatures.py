from copy import deepcopy
import json
import unittest

from tools.python_signatures import DLL,FILE,annotate


class PythonSignatures(unittest.TestCase):
    def setUp(self):
        self.report=json.loads(FILE.read_text())
        self.rows={name:dict(project='ReBF2',dll=DLL,api=name,owners=['BF2.exe'])
                   for name in self.report['functions'].keys()|self.report['data'].keys()}
        for name in self.report['data']:
            self.rows[name]['declaration']='i386 PE data export (non-executable section)'
        self.kinds=dict(data=list(self.report['data']),total=len(self.rows),python='2.3.4',forwarded=[])

    def test_abi(self):
        annotate(self.rows.values(),self.report,self.kinds)
        self.assertEqual(self.rows['PyFloat_FromDouble']['argument_bits'],[64])
        self.assertEqual(self.rows['PyCObject_FromVoidPtr']['words'],2)
        self.assertEqual(self.rows['Py_Initialize']['words'],0)
        self.assertIsNone(self.rows['PyErr_Format']['words'])
        self.assertEqual(self.rows['PyErr_Format']['argument_bits'],[32,32])
        self.assertNotIn('convention',self.rows['PyInt_Type'])
        self.assertIn('PyObject *',self.rows['PyExc_RuntimeError']['declaration'])

    def test_drift(self):
        for patch in (dict(python='2.4'),dict(data=[]),dict(total=1),dict(forwarded=['PyErr_Clear'])):
            with self.assertRaises(ValueError):
                annotate(self.rows.values(),self.report,dict(self.kinds,**patch))
        bad=deepcopy(self.report)
        bad['functions']['PyFloat_FromDouble']['bits']=[32]
        with self.assertRaises(ValueError):
            annotate(self.rows.values(),bad,self.kinds)
