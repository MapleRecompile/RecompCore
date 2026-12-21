from copy import deepcopy
import json
from pathlib import Path
import unittest
from tools.maple_stacks import attach_file_replay,key


class FileReplay(unittest.TestCase):
    def setUp(self):
        folder=Path(__file__).resolve().parents[1]/'docs/baselines'
        self.data=json.loads((folder/'maple-files-pair.json').read_text())
        self.rows=[]
        for line in json.loads((folder/'maple-offline-api.json').read_text()):
            if line.startswith('S8_API '):
                _,name,n=line.split()
                dll,api=key(name)
                self.rows.append(dict(project='ReMaple',dll=dll,api=api,calls={'chrome-offline':int(n)}))

    def test_current(self):
        attach_file_replay(self.rows,self.data)
        self.assertEqual(sum('scope' in row for row in self.rows),len(self.data['calls']))

    def test_partial_or_duplicate(self):
        for mutation in ('missing','window','socket','duplicate','stat','count','same'):
            data=deepcopy(self.data)
            k='advapi32.dll!RegCloseKey'
            if mutation=='missing':del data['calls'][k]
            if mutation=='window':del data['calls']['user32.dll!DialogBoxParamA']
            if mutation=='socket':del data['calls']['WS2_32.dll!ord115']
            if mutation=='duplicate':data['calls']['ADVAPI32.dll!RegCloseKey']=data['calls'][k]
            if mutation=='stat':data['stat_inputs']['stat_ctime']+=1
            if mutation=='count':data['calls'][k]+=1
            if mutation=='same':data['wasm']=data['reference']
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                attach_file_replay(deepcopy(self.rows),data)
