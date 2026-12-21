from io import StringIO
import unittest
from tools.call_differences import differences


class CallDifferences(unittest.TestCase):
    def setUp(self):
        self.bf=StringIO('dll,api,cold_direct,cold_resumed,cold_wasm,warm_direct,warm_resumed,warm_wasm\nk,F,3,1,2,0,0,0\n')
        self.maple=StringIO('dll,api,chrome-offline_entered,audio-cold_entered,audio-warm_entered,fourth-job-cold_entered,fourth-job-warm_entered\nk,G,8,0,0,9,0\n')
        self.rows=[dict(project='ReBF2',dll='k',api='F',calls={'oman-cold':5}),
                   dict(project='ReMaple',dll='k',api='G',calls={'chrome-offline':8,'fourth-job-cold':12})]

    def test_accounting(self):
        out=StringIO()
        self.assertEqual(differences(self.rows,self.bf,self.maple,out),{'oman-cold':1,'fourth-job-cold':1})
        self.assertEqual(out.getvalue().splitlines()[1:],['ReBF2,k,F,oman-cold,5,6,1,4,2,',
                                                       'ReMaple,k,G,fourth-job-cold,12,9,-3,,,9'])

    def test_coverage_change_is_not_a_delta(self):
        for bf in (StringIO(),self.bf):
            with self.assertRaises(ValueError):
                differences(self.rows if bf is not self.bf else self.rows[1:],bf,self.maple,StringIO())
