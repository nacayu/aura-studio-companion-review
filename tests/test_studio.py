import asyncio
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np
import bridge
import music
import scenes
from control import apply_scene
from transport import Lighting

class ScenesTest(unittest.TestCase):
    def test_work_roundtrip_and_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'works.json'
            work={'name':'海','steps':[{'seconds':4,'scene':{'mode':'solid','color':'#1234AB','brightness':40}}]}
            scenes.store([work],path)
            self.assertEqual(scenes.load(path)[0]['steps'][0]['scene']['color'],'#1234ab')
            with self.assertRaises(ValueError): scenes.store([work,work],path)
            path.write_text('broken',encoding='utf8')
            with self.assertRaises(ValueError): scenes.store([work],path)
            self.assertEqual(path.read_text(encoding='utf8'),'broken')
    def test_rejects_invalid_steps(self):
        with self.assertRaises(ValueError): scenes.validate_work({'name':'x','steps':[{'seconds':0,'scene':{'mode':'solid'}}]})
        with self.assertRaises(ValueError): scenes.validate({'color':'#123'})
        with self.assertRaises(ValueError): scenes.validate({'brightness':True})
    def test_song_preferences_are_explicit_and_removable(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'songs.json'; scenes.remember_song('歌','人',2,path)
            self.assertEqual(scenes.load_preferences(path)['songs']['歌\0人'],2)
            scenes.clear_song_preferences(path); self.assertEqual(scenes.load_preferences(path)['songs'],{})

class AudioTest(unittest.TestCase):
    def test_synthetic_silence_and_bass(self):
        silence=music.features(np.zeros((4000,2)))
        tone=np.sin(2*np.pi*100*np.arange(4000)/16000)*0.2
        bass=music.features(tone)
        self.assertEqual(silence['level'],0)
        self.assertGreater(bass['level'],0.5)
        self.assertGreater(bass['bass'],0.9)
    def test_coarse_tempo_and_silence(self):
        values=[.8 if i%5==0 else .05 for i in range(160)]
        self.assertEqual(music.estimate_bpm(values),120)
        self.assertIsNone(music.estimate_bpm([0.0]*160))

class FakeSpeaker:
    def __init__(self): self.light=Lighting(True,40,21,1,1,{21:40},{21:(0xc0,1,2,3)}); self.calls=[]
    async def set_brightness(self,v): self.calls.append(('brightness',v)); self.light=replace(self.light,brightness=v)
    async def set_color(self,p,v): self.calls.append(('color',v)); self.light=replace(self.light,colors={p:v})
    async def set_pattern(self,p): self.calls.append(('pattern',p)); self.light=replace(self.light,pattern=p)
    async def set_dynamics(self,v): self.calls.append(('dynamics',v)); self.light=replace(self.light,dynamics=v)
    async def set_element(self,v): self.calls.append(('element',v)); self.light=replace(self.light,element=v)
    async def set_switch(self,v): self.calls.append(('switch',v)); self.light=replace(self.light,enabled=v)

class ControlTest(unittest.TestCase):
    def test_supported_scene_and_skips_unchanged(self):
        async def run():
            s=FakeSpeaker(); out=await apply_scene(s,{'mode':'solid','color':'#010203','brightness':40})
            self.assertTrue(out['confirmed']); self.assertEqual(s.calls,[])
            await apply_scene(s,{'color':'#112233','brightness':50})
            self.assertEqual(s.light.colors[21],(0xc0,17,34,51)); self.assertEqual(s.light.brightness,50)
        asyncio.run(run())
    def test_unsupported_mode_and_color_are_reported(self):
        async def run():
            s=FakeSpeaker(); s.light=replace(s.light,colors={21:(1,)})
            out=await apply_scene(s,{'mode':'aurora','color':'#ffffff'})
            self.assertEqual(len(out['warnings']),2); self.assertEqual(s.calls,[])
        asyncio.run(run())

class BridgeTest(unittest.TestCase):
    def test_loopback_routes_authenticated_requests_and_cleans_up(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'bridge.json'
            with patch('bridge.endpoint_file',return_value=path):
                server=bridge.Bridge(lambda request:{'echo':request['payload']})
                try:
                    self.assertEqual(bridge.call('scene',{'brightness':42}),{'echo':{'brightness':42}})
                    info=json.loads(path.read_text()); info['token']='wrong'; path.write_text(json.dumps(info))
                    with self.assertRaises(RuntimeError): bridge.call('scene',{})
                    info['token']=server.token; path.write_text(json.dumps(info))
                finally: server.close()
                self.assertFalse(path.exists())

if __name__=='__main__': unittest.main()
