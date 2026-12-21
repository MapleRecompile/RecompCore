import unittest
from tools.maple_stacks import attach,summarize


class OfflineStacks(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(project='ReMaple',dll='test.dll',api=api,convention=cc,words=n,
                        calls={'chrome-offline':count}) for api,cc,n,count in [
            ('A','stdcall',2,3),('B','cdecl',None,1),('C','thiscall',0,1)]]
        self.data=dict(reference='a'*64,wasm='b'*64,
                       counts=['S8_API Test.dll!A 3','S8_API Test.dll!B 1','S8_API Test.dll!C 1'],
                       stacks=['S11_STACK Test.dll!A 2 2 2 12 0 0 0',
                               'S11_STACK Test.dll!A 2 1 1 12 0 0 0',
                               'S11_STACK Test.dll!B 255 1 1 4 0 0 0',
                               'S11_STACK Test.dll!C 0 1 1 4 0 0 0'])

    def test_paired_counts(self):
        from tools.maple_stacks import paired_counts
        raw=self.data
        raw['counts'].append('S8_BOUNDARY imports=5 denied_snapshot=0 unavailable_netbios=0')
        lookup='S11_RESOLVE Test.dll!A 1'
        control=dict(raw,sha=raw['reference'],lookups=[lookup,lookup],milestones=['entry','exit'])
        probe=dict(control,sha=raw['wasm'])
        report=summarize(raw)
        self.assertEqual(paired_counts(report,raw,control,probe)[lookup],2)
        for change in (dict(lookups=[lookup]),dict(milestones=['exit','entry']),
                       dict(sha=control['sha']),dict(stacks=[]),dict(counts=[])):
            with self.assertRaises(ValueError):
                paired_counts(report,raw,control,dict(probe,**change))

    def test_slots(self):
        attach(self.rows,summarize(self.data))
        self.assertEqual([r['checked'] for r in self.rows],[3,1,1])

    def test_unbalanced(self):
        for fields in ('2 2 2 8 0 0 0','254 2 2 4 0 0 0','2 2 2 12 1 0 0',
                       '2 2 2 12 0 1 0','2 2 2 12 0 0 1','2 1 2 12 0 0 0',
                       '2 1 1 12 0 0 0','1 2 2 8 0 0 0'):
            self.data['stacks'][0]='S11_STACK Test.dll!A '+fields
            with self.assertRaises(ValueError):
                summarize(self.data)

    def test_registry(self):
        for values in ([1,3,3,8],[2,3,3,4],[2,4,4,12],[2,3,True,12]):
            report=summarize(self.data)
            report['slots']['Test.dll!A']=values
            with self.assertRaises(ValueError):
                attach(self.rows,report)

    def test_unexpected_nonreturn(self):
        report=summarize(self.data)
        report['slots']['Test.dll!C']=[0,1,0,0]
        with self.assertRaisesRegex(ValueError,'non-returning'):
            attach(self.rows,report)

    def test_missing(self):
        report=summarize(self.data)
        del report['slots']['Test.dll!A']
        with self.assertRaises(ValueError):
            attach(self.rows,report)

    def test_x87_stack(self):
        from tools.maple_stacks import validate_slots
        index={('msvcrt.dll','_ftol'):dict(convention='x87',words=0)}
        called,checked=validate_slots(index,{'MSVCRT.dll!_ftol':[255,7,7,4]})
        self.assertEqual(checked,called)
        self.assertEqual(checked['msvcrt.dll','_ftol'],7)
        for malformed in ([255,7,7,8],[0,7,7,4],[255,7,8,4]):
            with self.assertRaises(ValueError):
                validate_slots(index,{'MSVCRT.dll!_ftol':malformed})

    def test_game_reports(self):
        import json
        from pathlib import Path
        from tools.maple_stacks import game_returns
        baseline=Path(__file__).resolve().parents[1]/'docs/baselines'
        def load(name):
            return json.loads((baseline/f'maple-{name}.json').read_text())
        ref=load('audio-api')
        offline=load('stack')
        import csv
        with (baseline.parent/'plan/api-ledger.csv').open() as stream:
            index={(r['dll'],r['api']):dict(convention=r['convention'],words=int(r['stack_words'] or 0))
                   for r in csv.DictReader(stream) if r['project']=='ReMaple'}
        def verify(data):
            return game_returns(index,ref,data,offline)
        original=load('audio-stack')
        self.assertEqual(set(verify(original)),{'cold','warm'})
        with self.assertRaises(ValueError):
            verify(dict(original,wasm='a'*64))
        with self.assertRaisesRegex(ValueError,'different stack build'):
            game_returns(index,dict(ref,wasm=original['wasm']),original,offline)
        for field in ('resolved','absent'):
            data=load('audio-stack')
            items=data['reports']['cold'][field]
            items[next(iter(items))]+=1
            with self.assertRaisesRegex(ValueError,'changed lookup count audio cold '+field):
                verify(data)
        for field in ('resolved','absent','calls','stacks'):
            data=load('audio-stack')
            items=data['reports']['warm'][field]
            if field=='stacks':
                items.pop()
            else:
                items.popitem()
            with self.assertRaises(ValueError):
                verify(data)
        data=load('audio-stack')
        slots=data['reports']['cold']['stacks']
        i=next(i for i,s in enumerate(slots) if '!ExitProcess ' in s)
        slots[i]=slots[i].replace(' 1 1 0 0 0 0 0',' 1 1 1 8 0 0 0')
        with self.assertRaisesRegex(ValueError,'unreviewed'):
            verify(data)

    def test_route_tls_counters(self):
        from tools.maple_stacks import check_tls_calls
        before={'kernel32.dll!'+k:n for k,n in [('TlsAlloc',6),('TlsSetValue',12),
                ('TlsGetValue',147),('GetLastError',98),('SetLastError',103)]}
        after=before.copy()
        for name in ('TlsGetValue','GetLastError','SetLastError'):
            after['kernel32.dll!'+name]+=7
        check_tls_calls(before,after)
        for name in after:
            with self.assertRaises(ValueError):check_tls_calls(before,{**after,name:after[name]+1})
            with self.assertRaises(ValueError):check_tls_calls(before,{k:v for k,v in after.items() if k!=name})
