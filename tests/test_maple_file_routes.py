"""Check the retained evidence without launching a local world."""
import json
from pathlib import Path
import re
import unittest

from recompcore.candidate import _frames


ROUTES={
    'audio':['login','field','inventory','closed','west','east'],
    'fourth-job':['login','field','ArrowRight','ArrowLeft','maple-warrior'],
}


def check(data):
    if set(data)!={'control','current'} or data['control']['wasm']==data['current']['wasm']:
        raise ValueError('missing file comparison')
    for variant in data.values():
        if not re.fullmatch('[0-9a-f]{64}',variant['wasm']):
            raise ValueError('invalid file build')
        for scene,states in ROUTES.items():
            n=len(states)
            frames=_frames(variant[scene],n,'v083-startup.wasm',scene,states)
            for offset in (0,n):
                group={f['state']:f['hash'] for f in frames[offset:offset+n]}
                if scene=='audio':
                    if group['inventory'] in (group['field'],group['closed']) or group['west']==group['east']:
                        raise ValueError('static inventory or portal')
                elif group['maple-warrior']==group['field']:
                    raise ValueError('missing skill change')


class FileRoutes(unittest.TestCase):
    def setUp(self):
        path=Path(__file__).resolve().parents[1]/'docs/baselines/maple-file-scenes.json'
        self.data=json.loads(path.read_text())

    def test_rounds(self):
        check(self.data)
        self.data['current']['wasm']=self.data['control']['wasm']
        with self.assertRaisesRegex(ValueError,'missing file comparison'):
            check(self.data)

    def test_missing_audio(self):
        for frame in self.data['control']['audio'][6:]:
            frame['sound']=False
        with self.assertRaisesRegex(ValueError,'audio'):
            check(self.data)

    def test_missing_skill(self):
        route=self.data['current']['fourth-job']
        route[-1]['hash']=route[-4]['hash']
        with self.assertRaisesRegex(ValueError,'skill'):
            check(self.data)
