from copy import deepcopy
import unittest
from tools.maple_media_pair import compare_samples, validate, GAME_PENDING, ROUTES


class MediaPair(unittest.TestCase):
    def setUp(self):
        self.index={ident:dict(convention='stdcall',words=1) for ident in GAME_PENDING}
        self.index['gdi32.dll','GetTextMetricsA']=dict(convention='stdcall',words=2)
        slots={'!'.join(k):[1,n,0,0] for k,n in GAME_PENDING.items()}
        samples={name:[] for name in slots}
        self.name='gdi32.dll!GetTextMetricsA'
        slots[self.name]=[2,6,6,12]
        samples[self.name]=[[i,1,12,1,77,56,111] for i in range(1,5)]
        self.report=dict(slots=slots,samples=samples,total=sum(r[1] for r in slots.values()),
                         frames=dict.fromkeys(ROUTES['audio'].split(),'a'*64))

    def test_samples_and_pending(self):
        validate(self.report,self.index,'audio')
        for mutation in ('pop','missing','negative','pending','order','entry'):
            data=deepcopy(self.report)
            rows=data['samples'][self.name]
            if mutation=='pop':rows[0][2]=8
            if mutation=='missing':rows.pop()
            if mutation=='negative':rows[0][-1]=-1
            if mutation=='pending':data['slots'][self.name][2]-=1
            if mutation=='order':rows[0][0]=4
            if mutation=='entry':del data['samples'][self.name]
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                validate(data,self.index,'audio')

    def test_diff_fields_and_length(self):
        rows=self.report['samples'][self.name]
        other=deepcopy(rows[:-1])
        for i in (1,3,4,6):other[1][i]+=1
        self.assertEqual(compare_samples(rows,other)['changes'],
                         dict(length=1,thread=1,eax=1,error=1,memory=1))

    def test_saved_pair(self):
        import json
        from io import StringIO
        from tools.maple_media_pair import ROOT, summarize_pairs
        result=json.loads((ROOT/'docs/baselines/maple-media-pair.json').read_text())
        matched=summarize_pairs(result,StringIO())
        self.assertIn('gdi32.dll!GetTextMetricsA',matched)
        self.assertNotIn('gdi32.dll!GetObjectA',matched)
        self.assertNotIn('kernel32.dll!ExitProcess',matched)
        for mutation in ('missing','same','invalid','inputs'):
            data=deepcopy(result)
            if mutation=='missing':del data['scenes']['audio-warm']
            if mutation=='same':data['builds']['control']=data['builds']['current']
            if mutation=='invalid':next(iter(data['scenes']['audio-cold']['entries'].values()))[4]=-1
            if mutation=='inputs':data['inputs'].clear()
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                summarize_pairs(data,StringIO())
