from copy import deepcopy
import unittest

from tools.input_evidence import checked_walk


class InputEvidence(unittest.TestCase):
    def setUp(self):
        self.sample=dict(keyboard=dict(queued=2,read=2,polls=4,dropped=0),trace=[
            [100,'keydown','KeyW'],[100,'message',256,87,1],
            [101,'buffer',17,128,1,5],[101,'buffer',17,128,0,5],
            [102,'GetKeyboardLayout',0x401000],[103,'sqrt',0x401010],
            [130,'keyup','KeyW'],[131,'buffer',17,0,0,7]])
        self.calls={'USER32.dll!GetKeyboardLayout':1,'MSVCR71.dll!sqrt':1}

    def test_delivery(self):
        result=checked_walk(self.sample,self.calls)
        self.assertEqual(result['reads'],[(101,'KeyW',True),(131,'KeyW',False)])
        self.assertEqual(result['messages'],[(100,'KeyW',True)])
        del self.sample['trace'][4:6]
        checked_walk(self.sample,{})

    def test_reject_invalid(self):
        for index,replacement in [
            (3,[101,'buffer',17,128,1,5]),(4,[99,'GetKeyboardLayout',0x401000]),
            (5,[103,'sqrt',0]),(6,[101,'keyup','KeyW']),
            (7,[131,'buffer',17,0,0,5]),(7,[131,'buffer',17,128,0,7]),
            (1,[100,'message',256,87,2]),(0,[100,'keydown','KeyZ']),
        ]:
            sample=deepcopy(self.sample)
            sample['trace'][index]=replacement
            with self.subTest(index=index,replacement=replacement),self.assertRaises(ValueError):
                checked_walk(sample,self.calls)
        with self.assertRaisesRegex(ValueError,'count mismatch'):
            checked_walk(self.sample,{})
        self.sample['keyboard']['read']=1
        with self.assertRaisesRegex(ValueError,'device read'):
            checked_walk(self.sample,self.calls)


class InputSites(unittest.TestCase):
    def test_join_and_pause(self):
        import json
        from pathlib import Path
        from tools.input_evidence import route_sites,attach_sites,IMPORTS
        from tools.game_calls import compare_rounds
        base=Path(__file__).resolve().parents[1]/'docs/baselines'
        data=json.loads((base/'bf-oman-input.json').read_text())
        compare_rounds(json.loads((base/'bf-oman-api.json').read_text()),data)
        modules='{"BF2.exe", 4194304, 7303168, 4445336, imports_1,\n{"dice_py.dll", 33554432, 1585152, 816760, imports_8,'
        sites=route_sites(data,modules)
        self.assertEqual(set(sites),set(IMPORTS))
        self.assertEqual(sites['sqrt'],('dice_py.dll',0xbd10d))
        self.assertEqual(sites['GetKeyboardLayout'],('BF2.exe',0x2adc4b))
        rows=[dict(api=k,dll=IMPORTS[k][0].lower(),project='ReBF2',owners=[v[0]],scope='Test.') for k,v in sites.items()]
        attach_sites(rows,sites)
        self.assertTrue(all('return PC' in row['scope'] for row in rows))
        rows[0]['owners']=[]
        with self.assertRaisesRegex(ValueError,'declaration'):
            attach_sites(rows,sites)
        for name,index,bad in [('MapVirtualKeyExA',2,17),('ToAsciiEx',2,87),
                               ('GetKeyboardState',-1,1),('message',4,0)]:
            altered=deepcopy(data)
            event=next(v for v in altered['input']['cold']['trace'] if v[1]==name)
            event[index]=bad
            with self.subTest(name=name),self.assertRaises(ValueError):
                route_sites(altered,modules)

    def test_join_release_order(self):
        import json
        from pathlib import Path
        from tools.input_evidence import join_order,checked_walk,compare_join
        from tools.game_calls import round_differences
        base=Path(__file__).resolve().parents[1]/'docs/baselines'
        control=json.loads((base/'bf-oman-input-sync.json').read_text())
        normal=json.loads((base/'bf-oman-input.json').read_text())
        ref=json.loads((base/'bf-oman-api.json').read_text())
        compare_join(ref,control,normal)
        with self.assertRaisesRegex(ValueError,'schedules'):
            compare_join(ref,normal,control)
        with self.assertRaisesRegex(ValueError,'control coverage'):
            compare_join(ref,dict(normal,sync_input=True),normal)
        delta=round_differences(normal,control)
        for mode in ('cold','warm'):
            sample=control['input'][mode]
            first,second=checked_walk(sample,control['calls'][mode])['reads'][:2]
            self.assertEqual(first[0],second[0])
            self.assertEqual(join_order(sample),'released')
            self.assertEqual(join_order(normal['input'][mode]),'held')
            self.assertEqual(delta[mode]['missing'],['USER32.dll!'+name for name in
                ['GetKeyboardLayout','GetKeyboardState','MapVirtualKeyExA','ToAsciiEx']])
            broken=deepcopy(sample)
            broken['trace']=[e for e in broken['trace'] if e[1]!='keyup']
            with self.assertRaisesRegex(ValueError,'join input order'):
                join_order(broken)

    def test_gdi_guest_round(self):
        import json
        from pathlib import Path
        from tools.input_evidence import checked_walk,join_order
        from tools.game_calls import round_differences
        base=Path(__file__).resolve().parents[1]/'docs/baselines'
        ref=json.loads((base/'bf-oman-api.json').read_text())
        run=json.loads((base/'bf-oman-gdi.json').read_text())
        self.assertFalse(run['sync_input'])
        delta=round_differences(ref,run)
        for mode,order in [('cold','released'),('warm','held')]:
            sample=run['input'][mode]
            counts=run['calls'][mode]
            checked_walk(sample,counts)
            self.assertEqual(join_order(sample),order)
            self.assertEqual(sample['keyboard']['dropped'],0)
            self.assertEqual({k:v for k,v in counts.items() if k.lower().startswith('gdi32.dll!')},
                             {'GDI32.dll!CreateSolidBrush':1})
            self.assertEqual(delta[mode]['added'],[])
            self.assertEqual(delta[mode]['missing'],[] if order=='held' else [
                'USER32.dll!'+k for k in ('GetKeyboardLayout','GetKeyboardState','MapVirtualKeyExA','ToAsciiEx')])

    def test_registry_and_stream_round(self):
        import json
        from pathlib import Path
        from tools.input_evidence import check_registry_round
        base=Path(__file__).resolve().parents[1]/'docs/baselines'
        ref=json.loads((base/'bf-oman-api.json').read_text())
        run=json.loads((base/'bf-oman-registry.json').read_text())
        check_registry_round(ref,run)
        for mode in ('cold','warm'):
            for key in ('MSVCR71.dll!fread','ADVAPI32.dll!RegOpenKeyExA'):
                changed=deepcopy(run)
                changed['calls'][mode][key]+=1
                with self.assertRaisesRegex(ValueError,'call count'):
                    check_registry_round(ref,changed)
        changed=deepcopy(run)
        del changed['calls']['warm']['MSVCR71.dll!fopen']
        with self.assertRaisesRegex(ValueError,'API set'):
            check_registry_round(ref,changed)

    def test_window_round(self):
        import json
        from pathlib import Path
        from tools.input_evidence import check_window_round
        base=Path(__file__).resolve().parents[1]/'docs/baselines'
        ref=json.loads((base/'bf-oman-api.json').read_text())
        run=json.loads((base/'bf-oman-window.json').read_text())
        check_window_round(ref,run)
        for mode in ('cold','warm'):
            changed=deepcopy(run)
            changed['calls'][mode]['USER32.dll!SetWindowPos']+=1
            with self.assertRaisesRegex(ValueError,'window call count'):
                check_window_round(ref,changed)
        with self.assertRaisesRegex(ValueError,'keyboard delivery'):
            check_window_round(ref,json.loads((base/'bf-oman-registry.json').read_text()))
