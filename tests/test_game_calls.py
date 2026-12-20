from tools.game_calls import events
import unittest


class GameCalls(unittest.TestCase):
    def test_aggregate(self):
        counts={'USER32.dll!DispatchMessageA':4,'DSOUND.dll!2':1}
        states='menu maps selection loading joined selected spawn turn move disconnect returned'.split()
        data=dict(wasm='a'*64,scene='return-menu',calls=dict(cold=counts,warm=counts),
                  frames={mode+'/'+s:'b'*64 for s in states for mode in ['cold','warm']})
        for mode in data['calls']:
            data['frames'][mode+'/selection']='1189e032d0e4655ae6d3fee5619990e8b3313df975aa1eef4fca19ae449a8cb2'
            data['frames'][mode+'/loading']='240adbaaac1147ccb4130c1a46a58c8359ac8569e6526c726fcbff8f623e6bec'
            data['frames'][mode+'/turn']='c'*64
            data['frames'][mode+'/move']='d'*64
        observations=list(events(data))
        self.assertEqual(len(observations),4)
        self.assertEqual(observations[-1]['api'],'#2')
        self.assertEqual(observations[-1]['scene'],'oman-warm')
        for field in ('selection','loading'):
            key='cold/'+field
            saved=data['frames'][key]
            data['frames'][key]='0'*64
            with self.assertRaisesRegex(ValueError,'unexpected map'):
                list(events(data))
            data['frames'][key]=saved
        data['frames']['warm/move']='c'*64
        with self.assertRaisesRegex(ValueError,'static'):
            list(events(data))
        data['frames'].pop('warm/spawn')
        with self.assertRaises(ValueError):
            list(events(data))

    def test_maple_routes(self):
        from tools.maple_calls import events as replay, summarize, ROUTES
        lines=['S11_RESOLVE xp.dll!fun 1','S11_RESOLVE xp.dll!missing 0',
               'S8_API xp.dll!ord12 1','S8_API xp.dll!ord12 2',
               'S8_BOUNDARY imports=3 denied_snapshot=0 unavailable_netbios=0']
        for bad in (lines[:-1],lines[1:],lines+lines,lines[:2]+lines[3:],lines+['other']):
            with self.assertRaises(ValueError):
                summarize(bad)
        report=summarize(lines)
        report['frames']={s:'a'*64 for s in ROUTES['fourth-job'].split()}
        data=dict(scene='fourth-job',wasm='f'*64,reports=dict(cold=report,warm=report))
        with self.assertRaisesRegex(ValueError,'static'):
            list(replay(data))
        report['frames']['login']='b'*64
        rows=list(replay(data))
        self.assertEqual(len(rows),6)
        self.assertEqual([r['count'] for r in rows if r['api']=='#12'],[3,3])
        self.assertEqual([r['found'] for r in rows if r['api']=='missing'],[False,False])
        report['total']=4
        with self.assertRaises(ValueError):
            list(replay(data))
        report['total']=3
        del report['frames']['field']
        with self.assertRaises(ValueError):
            list(replay(data))
