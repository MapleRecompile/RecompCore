import json
from pathlib import Path
import tempfile
import unittest

from recompcore.candidate import promote
from recompcore.release import digest


class Candidate(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.old=self.root/'old'
        self.old.mkdir()
        (self.root/'current').symlink_to('old')
        self.base=self.old/'binary'
        self.base.write_bytes(b'previous')
        self.stage=self.root/'stage'
        self.stage.mkdir()
        binary=self.stage/'binary'
        binary.write_bytes(b'updated')
        self.observation=dict(scenario='fault',step=1,seed=4,reason='untranslated_pc',
                              category='candidate',module='test',image='a'*64,target=4100,
                              build=digest(self.base))
        self.record=dict(entries=['00001004'],observation=self.observation,
                         build=digest(binary),fixture=False,original=digest(self.base),status='pending-browser')
        self.calls=[]
        self.save()

    def save(self):
        (self.stage/'candidate.json').write_text(json.dumps(self.record))

    def replay(self,stage,scene,seed,build):
        self.calls.append(scene)
        return [dict(mode=mode,index=index,scene=scene,seed=seed,build=build,browser=True,passed=True)
                for mode in ('cold','warm') for index in range(2)]

    def promote(self,runner):
        return promote(self.stage,self.root,self.base,'binary',['binary'],['menu','fault','play'],runner)

    def test_order(self):
        result=self.promote(self.replay)
        self.assertEqual(self.calls,['fault','menu','play'])
        self.assertEqual((self.root/'current').resolve(),result)
        self.assertEqual(json.loads((result/'verified.json').read_text())['entries'],['00001004'])
        self.assertEqual(self.base.read_bytes(),b'previous')

    def test_reject(self):
        for field,bad in [('mode','cold'),('build','stale'),('passed',False),('seed',0),
                          ('index',0),('scene','other'),('browser',False)]:
            def broken(*args):
                rows=self.replay(*args)
                rows[-1][field]=bad
                return rows
            with self.assertRaises(ValueError):
                self.promote(broken)
            self.assertEqual((self.root/'current').resolve(),self.old)
        for change in [dict(entries=[]),dict(fixture=True),dict(original='a'*64)]:
            saved=self.record
            self.record={**saved,**change}
            self.save()
            with self.assertRaises(ValueError):
                self.promote(self.replay)
            self.record=saved

    def test_unavailable_and_timeout(self):
        with self.assertRaises(ValueError):
            self.promote(None)
        def timeout(*args):
            raise TimeoutError
        with self.assertRaises(TimeoutError):
            self.promote(timeout)
        self.assertEqual((self.root/'current').resolve(),self.old)
        self.assertFalse((self.stage/'verified.json').exists())

    def test_mutation(self):
        def change(*args):
            (self.stage/'extra').write_text('changed')
            return self.replay(*args)
        with self.assertRaises(ValueError):
            self.promote(change)
        self.assertEqual((self.root/'current').resolve(),self.old)
        self.assertFalse(list(self.root.glob('release-*')))

    def test_adapter_timeout_cleanup(self):
        import subprocess
        from recompcore.candidate import browser_runner
        script=self.root/'replay.py'
        script.write_text("""import signal, tempfile, time
from pathlib import Path
def stop(*args):
    raise SystemExit(1)
signal.signal(signal.SIGTERM,stop)
with tempfile.TemporaryDirectory(dir=Path(__file__).parent,prefix='profile-'):
    try:
        time.sleep(30)
    finally:
        Path(__file__).with_suffix('.closed').touch()
""")
        with self.assertRaises(subprocess.TimeoutExpired):
            self.promote(browser_runner(script,timeout=1))
        self.assertTrue(script.with_suffix('.closed').exists())
        self.assertFalse(list(self.root.glob('profile-*')))
        self.assertEqual((self.root/'current').resolve(),self.old)

    def test_successive_repairs(self):
        from recompcore.candidate import active_candidate
        first=self.promote(self.replay)
        self.assertEqual(active_candidate(self.root,self.base,'binary'),(first/'binary',['00001004']))
        self.stage.mkdir()
        (self.stage/'binary').write_bytes(b'second')
        self.record.update(original=digest(first/'binary'),build=digest(self.stage/'binary'))
        self.observation.update(build=self.record['original'],target=4108)
        self.record['entries']=['0000100c']
        for inherited in ([],['00001004','0000100c']):
            self.record['inherited']=inherited
            self.save()
            with self.assertRaisesRegex(ValueError,'verified entries'):
                self.promote(self.replay)
        self.record['inherited']=['00001004']
        self.save()
        second=self.promote(self.replay)
        self.assertEqual(active_candidate(self.root,self.base,'binary'),
                         (second/'binary',['00001004','0000100c']))
        self.assertEqual(json.loads((second/'verified.json').read_text())['previous'],first.name)
        self.base.write_bytes(b'other game')
        with self.assertRaisesRegex(ValueError,'original build'):
            active_candidate(self.root,self.base,'binary')
        self.base.write_bytes(b'previous')
        (second/'candidate.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'changed release'):
            active_candidate(self.root,self.base,'binary')
