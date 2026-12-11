import asyncio
import json
from pathlib import Path
import struct
import tempfile
import unittest

import presets
from transport import AuraSession, parse_lighting


def light_frame(patterns):
    def tlv(tag, value): return bytes([tag, len(value)]) + value
    data = b''.join([
        tlv(0x99,b'\x01'), tlv(0x45,b'\x40'), tlv(0x4f,b'\x11'),
        tlv(0x4d,b'\x02'), tlv(0x4b,b'\x01'),
        *(tlv(0x4c,bytes([pattern,level])) for pattern,level in patterns),
    ])
    return bytes([0xaa,0x32,len(data)+1,0]) + data


def eq_frame(category):
    bands=[(0,0.0,125.0,.707),(1,.5,250.0,2.0),(1,-1.0,500.0,2.0),
           (1,0.0,1000.0,2.0),(1,0.0,2000.0,2.0),
           (1,0.0,4000.0,2.0),(2,0.0,8000.0,.707)]
    payload=bytes([category,0xc2,len(bands)])+struct.pack('<I',48000)
    payload+=b''.join(struct.pack('<Bfff',*band) for band in bands)
    return b'\xaa\xe2'+len(payload).to_bytes(2,'little')+payload


class LightingTests(unittest.TestCase):
    def test_partial_response_keeps_previously_discovered_modes(self):
        full=parse_lighting(light_frame([(16,60),(17,20),(18,70)]))
        partial=parse_lighting(light_frame([(17,25)]),full)
        self.assertEqual(partial.pattern_brightness,{16:60,17:25,18:70})
        self.assertEqual(full.pattern_brightness[17],20)

    def test_truncated_frame_is_rejected(self):
        with self.assertRaises(ValueError): parse_lighting(light_frame([(17,20)])[:-1])


class EqualizerTests(unittest.TestCase):
    def test_preset_and_custom_responses(self):
        async def check():
            speaker=AuraSession()
            for category in (6,0xc2):
                async def fake_request(command, reply, category=category): return eq_frame(category)
                speaker.request=fake_request
                result=await speaker.read_equalizer()
                self.assertEqual(len(result),7)
                self.assertEqual(result[1][1],.5)
                self.assertEqual(speaker.equalizer_payload[0],category)
        asyncio.run(check())


class PresetTests(unittest.TestCase):
    def test_multiple_saved_curves_duplicates_and_delete(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'presets.json'
            presets.save_new('摇滚',[1,2,0,0,0,0,-1],path)
            presets.save_new('夜间',[0]*7,path)
            with self.assertRaises(ValueError): presets.save_new('摇滚',[0]*7,path)
            self.assertEqual([x['name'] for x in presets.load(path)],['摇滚','夜间'])
            presets.delete('摇滚',path)
            self.assertEqual([x['name'] for x in presets.load(path)],['夜间'])

    def test_corrupt_file_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'presets.json'; path.write_text('invalid',encoding='utf-8')
            with self.assertRaises(ValueError): presets.save_new('new',[0]*7,path)
            self.assertEqual(path.read_text(encoding='utf-8'),'invalid')


if __name__=='__main__':
    unittest.main()
