from pathlib import Path
import tempfile
import unittest
import json
from recompcore.release import publish,digest
from recompcore.diagnostics import decode
from recompcore.pe import Module


class Transaction(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.base=self.root/'original'
        self.base.mkdir()
        (self.root/'current').symlink_to('original')
        self.mod=Module('unit','a'*64,4096,256)
        (self.base/'app.wasm').write_bytes(b'before')
        (self.base/'manifest.json').write_text(json.dumps(dict(image=self.mod.digest,
            module=self.mod.name,entries=[0],fixture=True)))
        self.fault=decode('S3_STOP untranslated_pc 00001004',[self.mod],
                          digest(self.base/'app.wasm'),'sample',0)

    def test_failures(self):
        initial=digest(self.base/'manifest.json')
        for failure in ('compile','link','duplicate','missing','scene','timeout','offline'):
            def build(old,stage,fault):
                if failure in ('compile','link'): raise RuntimeError(failure)
                (stage/'app.wasm').write_bytes(b'new')
                return [0,4],{'duplicate':[0,4,4],'missing':[0]}.get(failure,[0,4])
            def test(*args):
                if failure=='timeout': raise TimeoutError
                if failure=='scene': raise AssertionError
                return 'fixture'
            with self.assertRaises((RuntimeError,ValueError,TimeoutError,AssertionError)):
                publish(self.root,self.mod,self.fault,lambda _:True,build,test)
            self.assertEqual((self.root/'current').resolve(),self.base)
            self.assertEqual(digest(self.base/'manifest.json'),initial)
            self.assertEqual(digest(self.base/'app.wasm'),self.fault.build)
            self.assertFalse(list(self.root.glob('release-*')))

    def test_stalled(self):
        from recompcore.release import recover_scenario
        fault = decode('S3_STOP untranslated_pc 00001000',[self.mod],
                       digest(self.base/'app.wasm'),'sample',0)
        with self.assertRaisesRegex(RuntimeError,'unchanged'):
            recover_scenario(self.root,self.mod,lambda _:fault,lambda _:True,None,None)

    def test_known_entry_still_checks_bundle(self):
        path=self.base/'manifest.json'
        old=json.loads(path.read_text())
        for entries,build in [([0,4],'0'*64),([0,4,4],self.fault.build)]:
            path.write_text(json.dumps(dict(old,entries=entries,build=build)))
            with self.assertRaises(ValueError):
                publish(self.root,self.mod,self.fault,lambda _:True,None,None)
