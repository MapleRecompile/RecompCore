import unittest
from recompcore.pe import Module
from recompcore.diagnostics import decode

class Stops(unittest.TestCase):
    def test_formats(self):
        def read(raw):
            return decode(raw,[Module('a','a'*64,4096,1024)],'b'*64,'boot',1)
        a=read('S3_STOP unknown_indirect_jump 00001008')
        b=read(dict(reason='guest fault 6',regs=['0']*8+['1008'],last='1004',callers=[[0,1],[2,4100]]))
        self.assertEqual(a.key,b.key)
        self.assertEqual((b.rva,b.caller,b.stack),(8,4100,((2,4100),)))
        self.assertEqual(read('S3_STOP untranslated_pc 00000000').category,'memory')
        self.assertEqual(read('S3_STOP unimplemented_import 00001008').category,'win32')

    def test_stop_context(self):
        log=('S3_STOP untranslated_pc 00001010 00001000\nS3_STACK 00001018\n'
             'S3_STOP unknown_indirect_call 00001008 00001004 fn\n'
             'S3_REG 00000001 00000002 00000003 00000004 00000005 00000006 00000007 00000008 fs=0\n'
             'S3_STACK 00000000 0000100c ffffffff\nS3_COUNTER instructions=1 fallback=0')
        fault=decode(log,[Module('a','a'*64,4096,1024)],'b'*64,'boot',2)
        self.assertEqual((fault.target,fault.caller),(4104,4100))
        self.assertEqual(fault.stack,((1,4108),))
        self.assertEqual(fault.registers,(*range(1,9),4100))

    def test_journal(self):
        from concurrent.futures import ThreadPoolExecutor
        import json
        import tempfile
        from pathlib import Path
        from recompcore.diagnostics import record_fault
        mod=Module('a','a'*64,4096,1024)
        log=('S3_STOP unknown_indirect_jump 00001008 00001004\nS3_THREAD 12\n'
             'S3_STACK 00001004 12345678\nS3_COUNTER instructions=1099511627776 fallback=0')
        first=decode(log,[mod],'b'*64,'login',3,123)
        with tempfile.TemporaryDirectory() as folder:
            with ThreadPoolExecutor(2) as pool:
                outputs=list(pool.map(lambda _:record_fault(folder,first),range(4)))
            self.assertEqual(len(set(outputs)),1)
            self.assertEqual(list(Path(folder).iterdir()),[outputs[0]])
            data=json.loads(outputs[0].read_text())
            self.assertEqual(data['transfer'],'indirect_jump')
            self.assertEqual(data['thread'],12)
            self.assertEqual(data['instructions'],2**40)
            self.assertEqual(data['stack'],[[0,4100]])
            self.assertEqual(data['seed'],123)
            other=decode(log,[mod],'c'*64,'login',3)
            self.assertNotEqual(record_fault(folder,other),outputs[0])
            stop=decode(log+'\nS3_STOP changed_or_unmapped_code 00001008',[mod],'b'*64,'login',4)
            self.assertEqual(stop.category,'memory')
            self.assertIsNone(stop.thread)
            self.assertNotEqual(record_fault(folder,stop),outputs[0])

    def test_invalid_observations(self):
        raw=dict(reason='guest fault 6',regs=[0]*8+[4104])
        for patch in ({'target':4100},{'build':'a'*64},{'thread':-1},{'transfer':'guessed'},{'seed':1},{'seed':False}):
            with self.assertRaises(ValueError):
                decode(dict(raw,**patch),[],'b'*64,'test',1)

    def test_snapshot_shapes(self):
        raw=dict(reason='guest fault 6',regs=[0]*8+[4104])
        for invalid in (None,{},dict(raw,regs='000000008'),dict(raw,regs=None),
                        dict(raw,callers={}),dict(raw,callers=['08']),dict(raw,callers=[None])):
            with self.subTest(record=invalid), self.assertRaises(ValueError):
                decode(invalid,[],'a'*64,'boot',0)
        raw['callers']=[[i,4104] for i in range(16)]+[None]
        fault=decode(raw,[Module('a','b'*64,4096,1024)],'a'*64,'boot',0)
        self.assertEqual(fault.stack,tuple((i,4104) for i in range(16)))

    def test_stop_context_cannot_mix_threads_or_transfers(self):
        from recompcore.diagnostics import last_stop
        log='S3_STOP unknown_indirect_call 00001008 00001004\n'
        for field in ['S3_THREAD 1','S3_STACK 00001008','S3_REG '+' '.join(['00000000']*8)]:
            with self.assertRaisesRegex(ValueError,'ambiguous'):
                last_stop(log+field+'\n'+field)
        function=last_stop(log)
        image=Module('game','a'*64,4096,1024)
        with self.assertRaisesRegex(ValueError,'contradictory transfer'):
            decode(dict(function,transfer='direct_jump'),[image],'b'*64,'play',1)
        fault=decode(dict(function,transfer='vtable'),[image],'b'*64,'play',1)
        self.assertEqual((fault.caller,fault.target,fault.transfer),(4100,4104,'vtable'))

    def test_truncated_or_extra_words(self):
        from recompcore.diagnostics import last_stop
        log='S3_STOP untranslated_pc 00001008 00001004\n'
        for label in ('S3_REG ', 'S3_STACK '):
            for words in (['00000000']*7+['123'], ['00000000']*9):
                with self.subTest(label=label,words=words), self.assertRaises(ValueError):
                    last_stop(log+label+' '.join(words))

    def test_worker_build(self):
        from recompcore.diagnostics import last_stop
        log='S3_STOP untranslated_pc 00001000\nS3_BUILD '+'b'*64+'\n'
        image=Module('a','a'*64,4096,1024)
        self.assertEqual(decode(log,[image],'b'*64,'startup',0).target,4096)
        with self.assertRaisesRegex(ValueError,'stale observation'):
            decode(log,[image],'c'*64,'startup',0)
        with self.assertRaises(ValueError):
            last_stop(log+'S3_BUILD '+'c'*64)
        self.assertNotIn('build',last_stop(log+'S3_STOP untranslated_pc 00001004'))

    def test_import_evidence(self):
        import tempfile
        from recompcore.diagnostics import record_fault
        image=Module('game','a'*64,4096,1024)
        def read(raw):
            return decode(raw,[image],'b'*64,'login',0)
        s3=read('S3_STOP unreviewed_import ffff0000 00001010 USER32.dll!#2\nS3_THREAD 1')
        self.assertEqual((s3.category,s3.interface,s3.target,s3.caller),
                         ('win32','USER32.dll!#2',0xffff0000,0x1010))
        def stop(name):
            return read(dict(reason='unimplemented '+name+' args 0xdecafbad 0x1',
                             regs=[0]*8+[0xffff0000],last='0x1010'))
        bf=stop('USER32.dll!CreateWindowExA')
        self.assertEqual((bf.category,bf.interface),('win32','USER32.dll!CreateWindowExA'))
        with tempfile.TemporaryDirectory() as tmp:
            path=record_fault(tmp,bf)
            self.assertNotIn('decafbad',path.read_text())
            self.assertNotEqual(path,record_fault(tmp,stop('USER32.dll!CreateWindowExW')))
        for bad in ['foo', 'dll!a b', 'dll!'+'a'*252]:
            with self.assertRaises(ValueError):
                stop(bad)

    def test_bf_terminal_stops(self):
        m=Module('module','a'*64,4096,1024)
        for reason,category in [('guest fault 7','stack'),('guest fault 2','callback'),
                                ('guest fault 3','arithmetic'),('blocked guest callback','scheduler'),
                                ('budget','scheduler')]:
            fault=decode(dict(reason=reason,regs=[0]*8+[4104]),[m],'b'*64,'boot',0)
            self.assertEqual((fault.category,fault.target),(category,4104))

    def test_no_fabricated_caller_or_target(self):
        raw=dict(reason='guest fault 6',regs=[0]*8+[4104],last=0,steps=0)
        self.assertIsNone(decode(raw,[],'a'*64,'boot',0).caller)
        for reason in ['unknown_indirect_call','untranslated_pc']:
            with self.assertRaisesRegex(ValueError,'missing guest target'):
                decode(dict(raw,reason=reason),[],'a'*64,'boot',0)
