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
                              thread=1,rva=4,registers=[0]*8+[4100],stack=[[0,4128]],
                              transfer='dispatch',build=digest(self.base))
        self.record=dict(entries=['00001004'],observation=self.observation,
                         build=digest(binary),fixture=False,original=digest(self.base),status='pending-browser')
        self.calls=[]
        self.save()

    def save(self):
        (self.stage/'candidate.json').write_text(json.dumps(self.record))

    def replay(self,stage,scene,seed,build):
        self.calls.append(scene)
        return [dict(mode=mode,index=index,scene=scene,seed=seed,build=build,browser=True,passed=True,
                     state='step'+str(index),hash=f'{index:064x}',sound=bool(index),log='private')
                for mode in ('cold','warm') for index in range(2)]

    def promote(self,runner):
        return promote(self.stage,self.root,self.base,'binary',['binary'],['menu','fault','play'],runner)

    def test_order(self):
        result=self.promote(self.replay)
        self.assertEqual(self.calls,['fault','menu','play'])
        self.assertEqual((self.root/'current').resolve(),result)
        self.assertEqual(json.loads((result/'verified.json').read_text())['entries'],['00001004'])
        self.assertEqual(self.base.read_bytes(),b'previous')
        frames=json.loads((result/'verified.json').read_text())['frames']['play']
        self.assertEqual(len(frames),4)
        self.assertEqual(frames[3],dict(state='step1',hash=f'{1:064x}',sound=True))

    def test_reject(self):
        for field,bad in [('mode','cold'),('build','stale'),('passed',False),('seed',0),
                          ('index',0),('scene','other'),('browser',False),('state','other'),('hash','bad'),('sound',1)]:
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

    def test_incomplete_stop_never_runs_browser(self):
        for patch in [dict(thread=None),dict(registers=[0]*8),dict(rva=4101),dict(transfer=None),
                      dict(stack=[[0,4100],[0,4104]]),dict(stack=[[64,4104]]),
                      dict(reason='guest fault 6',registers=[0]*8+[4104]),
                      dict(caller=4108,registers=[0]*8+[4104])]:
            self.record['observation']={**self.observation,**patch}
            self.save()
            with self.assertRaises(ValueError):
                self.promote(self.replay)
        self.assertFalse(self.calls)
        self.assertEqual((self.root/'current').resolve(),self.old)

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
        self.observation.update(build=self.record['original'],target=4108,rva=12,registers=[0]*8+[4108])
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

    def switch(self,expected,restore=None):
        from recompcore.candidate import switch_release
        return switch_release(self.root,self.base,'binary',expected,restore=restore)

    def test_restore_rechecks_original_stop(self):
        release=self.promote(self.replay)
        build=digest(release/'binary')
        self.switch(build)
        manifest=release/'verified.json'
        record=json.loads(manifest.read_text())
        path=release/'candidate.json'
        for patch in [dict(thread=None),dict(seed=True),dict(module=' '),dict(image='invalid'),
                      dict(target=4108,rva=12,registers=[0]*8+[4108])]:
            path.write_text(json.dumps(dict(self.record,observation={**self.observation,**patch})))
            record['files']['candidate.json']=digest(path)
            manifest.write_text(json.dumps(record))
            with self.assertRaises(ValueError):
                self.switch(digest(self.base),build)
            self.assertEqual((self.root/'current').resolve(),self.old)

    def test_roundtrip_chain(self):
        first=self.promote(self.replay)
        first_sha=digest(first/'binary')
        self.stage.mkdir()
        (self.stage/'binary').write_bytes(b'second')
        second_sha=digest(self.stage/'binary')
        self.record.update(original=first_sha,build=second_sha,entries=['0000100c'],inherited=['00001004'])
        self.observation.update(build=first_sha,target=4108,rva=12,registers=[0]*8+[4108])
        self.save()
        second=self.promote(self.replay)
        with self.assertRaisesRegex(ValueError,'stale'):
            self.switch(first_sha)
        backup=(first/'verified.json').read_bytes()
        (first/'verified.json').write_bytes(backup+b' ')
        with self.assertRaisesRegex(ValueError,'predecessor'):
            self.switch(second_sha)
        self.assertEqual((self.root/'current').resolve(),second)
        (first/'verified.json').write_bytes(backup)
        self.assertEqual(self.switch(second_sha),first/'binary')
        self.assertEqual(self.switch(first_sha),self.base)
        with self.assertRaisesRegex(ValueError,'predecessor'):
            self.switch(digest(self.base),second_sha)
        self.assertEqual(self.switch(digest(self.base),first_sha),first/'binary')
        self.assertEqual(self.switch(first_sha,second_sha),second/'binary')
        self.assertEqual(self.calls,['fault','menu','play']*2)

    def test_original_companion_and_switch_failure(self):
        from unittest.mock import patch
        loader=self.old/'loader.js'
        loader.write_bytes(b'original')
        first=self.promote(self.replay)
        expected=digest(first/'binary')
        loader.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'predecessor'):
            self.switch(expected)
        loader.write_bytes(b'original')
        before=set(self.root.iterdir())
        with patch('recompcore.candidate.os.replace',side_effect=OSError('rename')):
            with self.assertRaises(OSError):
                self.switch(expected)
        self.assertEqual((self.root/'current').resolve(),first)
        self.assertEqual(set(self.root.iterdir()),before)

    def test_concurrent_rollback(self):
        from concurrent.futures import ThreadPoolExecutor
        first=self.promote(self.replay)
        expected=digest(first/'binary')
        def attempt(_):
            try:
                return self.switch(expected)
            except ValueError as error:
                return str(error)
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(attempt,range(2)),[self.base,'stale active build'])
        self.assertEqual((self.root/'current').resolve(),self.old)

    def test_project_checkpoints(self):
        from recompcore.candidate import active_candidate
        routes={scene:['step0','step1'] for scene in ('menu','fault','play')}
        self.record['routes']=routes
        self.save()
        for bad in (['step0'],['step1','step0'],['step0','step0']):
            def broken(*args):
                rows=self.replay(*args)
                if args[1]!='play':
                    return rows
                return [dict(row,state=bad[row['index']]) for row in rows if row['index']<len(bad)]
            with self.assertRaisesRegex(ValueError,'project checkpoints'):
                self.promote(broken)
            self.assertEqual((self.root/'current').resolve(),self.old)
        saved=self.promote(self.replay)
        manifest=saved/'verified.json'
        original=json.loads(manifest.read_text())
        for change in ('omit','truncate','order','predecessor'):
            record=json.loads(json.dumps(original))
            if change=='omit':
                del record['scenes']['menu'],record['frames']['menu']
            elif change=='truncate':
                record['scenes']['menu']=1
                record['frames']['menu']=record['frames']['menu'][::2]
            elif change=='order':
                record['frames']['menu'].reverse()
            else:
                del record['predecessor']
            manifest.write_text(json.dumps(record))
            with self.assertRaises(ValueError):
                active_candidate(self.root,self.base,'binary')

    def test_invalid_routes_before_replay(self):
        for bad in (None,{},['menu'],{'menu':['one'],'play':[],'fault':['a','b']},
                    {'menu':['one'],'play':['two'],'fault':['a']}):
            self.record['routes']=bad
            self.save()
            with self.assertRaisesRegex(ValueError,'project routes'):
                self.promote(self.replay)
        self.assertFalse(self.calls)

    def test_project_cli(self):
        import subprocess
        import sys
        for wasm in ['web/bf2fx.wasm','v083-startup.wasm']:
            root=self.root/Path(wasm).stem
            stage=root/'stage'
            binary=stage/wasm
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b'updated')
            (stage/'candidate.json').write_text(json.dumps(self.record))
            with self.assertRaisesRegex(ValueError,'missing project routes'):
                promote(stage,root,self.base,wasm,[wasm],['menu','fault'],self.replay)
            self.assertFalse((root/'current').is_symlink())
            record=dict(self.record,routes={'menu':['step0','step1'],'fault':['step0','step1']})
            (stage/'candidate.json').write_text(json.dumps(record))
            saved=promote(stage,root,self.base,wasm,[wasm],['menu','fault'],self.replay)
            args=[sys.executable,'-B','-m','recompcore.candidate',root,self.base,wasm,'--expected']
            sha=digest(saved/wasm)
            self.assertEqual(subprocess.check_output([*args,sha,'--rollback'],text=True).strip(),str(self.base))
            self.assertFalse((root/'current').is_symlink())
            self.assertEqual(subprocess.check_output([*args,digest(self.base),'--restore',sha],
                                                      text=True).strip(),str(saved/wasm))
            self.assertEqual((root/'current').resolve(),saved)

    def test_audio_required_in_both_sessions(self):
        from recompcore.candidate import _frames
        for wasm,scene,flag in [('web/bf2fx.wasm','battle','routeAudio'),
                                ('v083-startup.wasm','audio','sound')]:
            rows=self.replay(self.stage,scene,0,'fixture')
            for row in rows:
                row[flag]=True
            _frames(rows,2,wasm,scene)
            for position in (1,3):
                rows[position][flag]=False
                with self.assertRaisesRegex(ValueError,'audio'):
                    _frames(rows,2,wasm,scene)
                rows[position][flag]=True
