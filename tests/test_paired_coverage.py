import csv
from io import StringIO
from pathlib import Path
import unittest
from tools.paired_coverage import paired

BASE=Path(__file__).resolve().parents[1]/'docs/baselines'


class PairedCoverage(unittest.TestCase):
    def sample(self,rows):
        output=StringIO()
        paired('project,dll,api,calls\n'+rows,BASE,output)
        return list(csv.DictReader(StringIO(output.getvalue())))

    def test_ordinal_and_snapshot_only(self):
        row,=self.sample('ReBF2,dsound.dll,#2,scene=1\nReBF2,dsound.dll,Other,scene=1\nReBF2,dsound.dll,Unused,\n')
        self.assertEqual(row['paired'],'1')
        self.assertIn('#2[boot-checked=2',row['paired_samples'])
        self.assertEqual(row['other_apis'],'Other')

    def test_project_and_case_boundaries(self):
        row,=self.sample('ReMaple,kernel32.dll,GetModuleFileNameW,scene=1\nReMaple,kernel32.dll,getmodulefilenamew,scene=1\nReMaple,kernel32.dll,LoadLibraryA,scene=1\n')
        self.assertEqual(row['paired_samples'],'GetModuleFileNameW[files=3]')
        self.assertEqual(row['other_evidence_only'],'2')

    def test_duplicate_observed(self):
        with self.assertRaisesRegex(ValueError,'duplicate'):
            self.sample('ReBF2,x.dll,call,scene=1\n'*2)
