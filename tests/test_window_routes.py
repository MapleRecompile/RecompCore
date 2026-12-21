import unittest
from tools.api_ledger import WINDOW_ROUTES, AUDIO_PROBES, PCM_MIXER, attach_window_routes, attach_wave_routes, checked_blocking


def row(api,words,dll='user32.dll'):
    return dict(api=api,project='ReMaple',dll=dll,words=words,argument_bits=[32]*words,convention='stdcall')


class WindowRoutes(unittest.TestCase):
    def windows(self):
        rows={}
        for api,(handler,n,*_) in WINDOW_ROUTES.items():
            item=rows[api]=row(api,n)
            if handler.startswith('guest_windows::'):
                item['project_bindings']=[dict(source='runtime/startup.cpp',handler=handler,arguments=str(n))]
            elif (handler.startswith('u_') and api!='PostMessageW') or api in (
                    'SetForegroundWindow','GetForegroundWindow','GetActiveWindow','SetFocus'):
                item['implementation']='user32.cpp::u_'+api
        return rows

    def test_late_bindings(self):
        rows=self.windows()
        attach_window_routes(rows.values())
        self.assertEqual(rows['MessageBeep']['browser'],'audio')
        self.assertIs(rows['MessageBeep']['blocking'],False)
        self.assertEqual(rows['SetFocus']['implementation'],'generated/s6_user32_vcl.cpp::queue_set_focus')
        self.assertEqual(rows['PostMessageW']['implementation'],'user32.cpp::u_PostMessageA')
        for item in rows.values():
            wait=checked_blocking(item,partial=True)
            if item['api'] in ('MoveWindow','SendDlgItemMessageA','GetMessageA','EnumThreadWindows'):
                self.assertTrue(wait.startswith('callback:'))

    def test_wrong_window_entry(self):
        for api,change in [('SetFocus',dict(implementation='other')),('GetWindowTextA',dict(project_bindings=[])),
                           ('PostMessageW',dict(words=3)),('RegisterClassA',dict(duplicate=True))]:
            rows=self.windows()
            rows[api].update(change)
            with self.assertRaisesRegex(ValueError,api):
                attach_window_routes(rows.values())

    def test_audio_probes(self):
        rows={}
        for api,(n,handler,_) in AUDIO_PROBES.items():
            item=rows[api]=row(api,n,'winmm.dll')
            if handler=='no_audio_device_id':
                item.update(wasm_winmm=True,status='stub',implementation='misc.cpp::nullptr',project_bindings=[dict(handler=handler,arguments=str(n),
                            source='backends/audio/miles.cpp')])
            elif api=='mixerOpen':
                item.update(replaced_words=6,project_bindings=[dict(handler=handler,arguments='5',
                            source='backends/audio/miles.cpp')])
            else:
                item['implementation']='misc.cpp::'+handler
        wave=rows['waveOutGetID']=row('waveOutGetID',2,'winmm.dll')
        attach_wave_routes(rows.values())
        self.assertEqual(len(PCM_MIXER),12)
        for api,(name,_) in PCM_MIXER.items():
            self.assertNotIn('abi_only',rows[api])
            self.assertEqual(rows[api]['isolated'],'waveout::pcm_mixer::'+name)
            self.assertIn('s4_waveout.cpp',rows[api]['mixer_location'])
        self.assertEqual({api for api in rows if 'abi_only' in rows[api]}, set())
        self.assertEqual(rows['mciSendCommandA']['error'],'MCIERROR')
        for patch in (dict(words=6),dict(replaced_words=5),dict(project_bindings=[])):
            with self.subTest(patch=patch),self.assertRaisesRegex(ValueError,'mixerOpen'):
                attach_wave_routes([dict(rows['mixerOpen'],**patch)])
        self.assertEqual(wave['isolated'],'waveout::wave_device_id')
        wave.update(implementation='different')
        with self.assertRaisesRegex(ValueError,'waveOutGetID'):
            attach_wave_routes(rows.values())
