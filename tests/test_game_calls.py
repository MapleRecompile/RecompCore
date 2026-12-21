from tools.game_calls import events
import unittest


class GameCalls(unittest.TestCase):
    def test_xp_dynamic_probes(self):
        from tools.maple_calls import check_xp_tls
        config='\n'.join('#define RECOMP_WINDOWS_'+part for part in
                         ('MAJOR 5u','MINOR 1u','BUILD 2600u','PLATFORM 2u'))
        scenes='chrome-offline audio-cold audio-warm fourth-job-cold fourth-job-warm'.split()
        def row(api):
            return dict(project='ReMaple',dll='kernel32.dll',api=api,owners=[],resolved={},
                        calls={} if api.startswith('F') else dict.fromkeys(scenes,1),
                        absent=dict.fromkeys(scenes,3) if api.startswith('F') else {})
        rows=[row('Fls'+op) for op in ('Alloc','Free','GetValue','SetValue')]
        rows.extend(row('Tls'+op) for op in ('Alloc','GetValue','SetValue'))
        check_xp_tls(rows,config)
        self.assertIn('Unresolved',rows[0]['scope'])
        for changed in (rows[1:],rows[:-1],rows+[rows[0]],
                        [dict(rows[0],absent=dict(rows[0]['absent'],extra=1)),*rows[1:]],
                        [dict(rows[0],absent=dict.fromkeys(scenes,True)),*rows[1:]],[dict(rows[0],owners=['game']),*rows[1:]],
                        [dict(rows[0],resolved={'audio-warm':1}),*rows[1:]],
                        [dict(rows[0],calls={'audio-warm':1}),*rows[1:]]):
            with self.assertRaises(ValueError):
                check_xp_tls(changed,config)
        with self.assertRaises(ValueError):
            check_xp_tls(rows,config.replace('5u','6u'))
        rows[0]['absent'].pop('chrome-offline')
        with self.assertRaises(ValueError):
            check_xp_tls(rows,config)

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
        from copy import deepcopy
        from tools.game_calls import compare_rounds,round_differences
        other=deepcopy(data)
        other['calls']['cold']=dict(counts,**{'DSOUND.dll!2':3})
        self.assertEqual(compare_rounds(data,other),dict(cold={'DSOUND.dll!2':2},warm={}))
        with self.assertRaisesRegex(ValueError,'binaries'):
            compare_rounds(data,dict(other,wasm='f'*64))
        del other['calls']['cold']['DSOUND.dll!2']
        with self.assertRaisesRegex(ValueError,'coverage changed'):
            compare_rounds(data,other)
        other['calls']['warm']=dict(counts,**{'USER32.dll!GetFocus':2})
        other['frames']['warm/menu']='f'*64
        delta=round_differences(data,other)
        self.assertEqual(delta['cold']['missing'],['DSOUND.dll!2'])
        self.assertEqual(delta['cold']['counts'],{})
        self.assertEqual(delta['warm']['added'],['USER32.dll!GetFocus'])
        self.assertIn('menu',delta['cold']['matching_frames'])
        self.assertNotIn('menu',delta['warm']['matching_frames'])
        with self.assertRaisesRegex(ValueError,'GetFocus'):
            compare_rounds(data,other)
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


class OmanTextReplay(unittest.TestCase):
    def test_archived_round_differences(self):
        from pathlib import Path
        import json
        from tools.game_calls import compare_rounds,round_differences
        base=Path(__file__).resolve().parents[1]/'docs/baselines'
        original=json.loads((base/'bf-oman-api.json').read_text())
        keyboard={'USER32.dll!'+k for k in ('GetKeyboardLayout','GetKeyboardState','MapVirtualKeyExA','ToAsciiEx')}
        for i in (1,2):
            report=json.loads((base/f'bf-oman-text-{i}.json').read_text())
            delta=round_differences(original,report)
            self.assertEqual(delta['cold']['missing'],[])
            missing=keyboard if i==1 else keyboard|{'MSVCR71.dll!sqrt'}
            self.assertEqual(set(delta['warm']['missing']),missing)
            for mode in ('cold','warm'):
                self.assertEqual(delta[mode]['added'],[])
                self.assertEqual(delta[mode]['matching_frames'],['loading','selection'])
                counts=report['calls'][mode]
                self.assertEqual(len(counts),434 if mode=='cold' else 434-len(missing))
                self.assertEqual(len(delta[mode]['counts']),{1:dict(cold=114,warm=120),2:dict(cold=113,warm=117)}[i][mode])
                self.assertEqual((counts['KERNEL32.dll!MultiByteToWideChar'],counts['KERNEL32.dll!WideCharToMultiByte']),
                                 (5298,813) if mode=='cold' else (5306,825))
            # A valid route does not certify equal API coverage.
            with self.assertRaisesRegex(ValueError,'coverage changed'):
                compare_rounds(original,report)

    def test_file_and_audio_rounds(self):
        import json
        from pathlib import Path
        from tools.game_calls import compare_rounds,round_differences,validate_route_checks,validate_walk
        from tools.input_evidence import checked_walk
        base=Path(__file__).resolve().parents[1]/'docs/baselines'
        original,plain,observed=[json.loads((base/f'bf-oman-{name}.json').read_text())
                                 for name in ('api','0f9c044','route-checks')]
        missing=['USER32.dll!'+name for name in ('GetKeyboardLayout','GetKeyboardState','MapVirtualKeyExA','ToAsciiEx')]
        for report,frequencies in ((plain,(114,116)),(observed,(113,119))):
            delta=round_differences(original,report)
            for mode,n in zip(('cold','warm'),frequencies):
                self.assertEqual(delta[mode]['added'],[])
                self.assertEqual(delta[mode]['missing'],[] if report is plain and mode=='cold' else missing)
                self.assertEqual(len(delta[mode]['counts']),n)
                self.assertTrue({'loading','selection'}<=set(delta[mode]['matching_frames']))
            with self.assertRaisesRegex(ValueError,'coverage changed'):
                compare_rounds(original,report)
        checks=observed['routeChecks']
        validate_route_checks(checks)
        for mode,item in checks.items():
            sample=observed['input'][mode]
            delivery=checked_walk(sample,observed['calls'][mode])
            self.assertEqual(len(validate_walk(sample,observed['calls'][mode],item)),2)
            with self.assertRaisesRegex(ValueError,'disagree'):
                validate_walk(sample,observed['calls'][mode],dict(item,walk=[1,31]))
            stats=dict(sample['keyboard'],queued=sample['keyboard']['queued']+1)
            with self.assertRaisesRegex(ValueError,'incomplete keyboard'):
                validate_walk(dict(sample,keyboard=stats),observed['calls'][mode],item)
            self.assertEqual(sample['keyboard']['dropped'],0)
            self.assertEqual(sample['keyboard']['queued'],sample['keyboard']['read'])
            self.assertEqual([f for f,key,_ in delivery['edges'] if key=='KeyW'],item['walk'])
            self.assertEqual(delivery['edges'][:2],[(495,'Escape',True),(496,'Escape',False)])
            self.assertGreater(delivery['reads'][0][0],496)
            for change in (dict(audioErrors=False),dict(plays=0),dict(modules=['attach']),
                           dict(walk=[0,30]),dict(walk=[item['walk'][0]]*2),
                           dict(frames=dict(item['frames'],move=True)),
                           dict(draws=dict(item['draws'],move=item['draws']['turn']))):
                with self.assertRaises(ValueError):
                    validate_route_checks({**checks,mode:{**item,**change}})
        with self.assertRaises(ValueError):
            validate_route_checks(dict(cold=checks['cold']))

    def test_mapping_host_round(self):
        import json
        from pathlib import Path
        from tools.game_calls import compare_rounds, round_differences
        from tools.input_evidence import checked_walk
        base=Path(__file__).resolve().parents[1]/'docs/baselines'
        before,after=[json.loads((base/f'bf-oman-{name}.json').read_text()) for name in ('api','mapping')]
        changes=compare_rounds(before,after)
        for mode,delta in round_differences(before,after).items():
            counts=after['calls'][mode]
            checked_walk(after['input'][mode],counts)
            self.assertEqual(len(counts),434)
            self.assertEqual(len(changes[mode]),113 if mode=='cold' else 120)
            self.assertEqual(delta['matching_frames'],['loading','selection'])
            self.assertEqual(sum(k.startswith('WS2_32.dll!') for k in counts),19)

    def test_offline_services(self):
        import json
        from pathlib import Path
        from tools.game_calls import round_differences,validate_route_checks
        from tools.api_ledger import OPTIONAL_MIN_CALLS
        base=Path(__file__).resolve().parents[1]/'docs/baselines'
        def load(name):
            return json.loads((base/(name+'.json')).read_text())
        old=load('bf-oman-api')
        new=load('bf-oman-offline-services')
        validate_route_checks(new['routeChecks'])
        linked=load('bf-import-parity')['optional']
        self.assertEqual(linked['wasm'],new['wasm'])
        for mode,delta in round_differences(old,new).items():
            self.assertFalse(delta['added'])
            self.assertFalse([key for key in delta['missing']
                              if key.split('!')[0].lower() in ('bf2voipserver.dll','binkw32.dll')])
            counts={dll.lower()+'!'+api:n for key,n in new['calls'][mode].items()
                    for dll,api in [key.split('!',1)]}
            for key,n in OPTIONAL_MIN_CALLS.items():
                self.assertGreater(counts[key],0)
                self.assertGreaterEqual(linked['counts'][key],n)
            created=counts['bf2voipserver.dll!??0CBF2VoipServer@BF2VoipServer@@QAE@XZ']
            self.assertGreaterEqual(created,2)
            self.assertEqual(created,counts['bf2voipserver.dll!??1CBF2VoipServer@BF2VoipServer@@QAE@XZ'])

    def test_bink_browser_and_isolated_coverage(self):
        import json
        from pathlib import Path
        from tools.api_ledger import BINK_ISOLATED
        from tools.game_calls import round_differences,validate_route_checks
        base=Path(__file__).resolve().parents[1]/'docs/baselines'
        def load(name):
            return json.loads((base/(name+'.json')).read_text())
        fixture=load('bf-import-parity')
        control=load('bf-oman-api')
        expected={'_BinkOpen@8':16,'_BinkClose@4':8,'_BinkSetSoundSystem@8':5}
        self.assertEqual(set(fixture['optional_exports']['bink']['words']),
                         set(expected)|{key.split('!')[1] for key in BINK_ISOLATED})
        for key,minimum in BINK_ISOLATED.items():
            self.assertGreaterEqual(fixture['optional']['counts'][key],minimum)
        for name in ('bf-oman-bink','bf-oman-bink-input'):
            run=load(name)
            self.assertEqual(fixture['wasm'],run['wasm'])
            validate_route_checks(run['routeChecks'])
            for mode,delta in round_differences(control,run).items():
                self.assertFalse(delta['added'])
                calls=run['calls'][mode]
                translated=False
                if name.endswith('-input'):
                    from tools.input_evidence import join_translation
                    from tools.game_calls import validate_walk
                    self.assertTrue(run['sync_input'])
                    sample=run['input'][mode]
                    validate_walk(sample,calls,run['routeChecks'][mode])
                    join=join_translation(sample,calls)
                    self.assertEqual(join['up']-join['down'],1)
                    self.assertEqual(join['held'],join['translated'])
                    translated=join['translated']
                missing=[] if translated else [
                    'USER32.dll!'+api for api in ('GetKeyboardLayout','GetKeyboardState','MapVirtualKeyExA','ToAsciiEx')]
                self.assertEqual(delta['missing'],missing)
                self.assertEqual({key.split('!')[1]:n for key,n in calls.items()
                                  if key.lower().startswith('binkw32.dll!')},expected)
                self.assertEqual(calls['KERNEL32.dll!SetThreadPriority'],5)
