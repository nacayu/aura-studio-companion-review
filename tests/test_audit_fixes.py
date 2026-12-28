"""Regression tests from the full-function audit (v0.4.0 pre-release)."""
import asyncio
import concurrent.futures
import json
import math
import os
import re
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import bridge
import control
import music
import scenes
import snapshot as snapshot_module
import transport
from transport import AuraSession, Lighting
from volume import ComputerVolume, VolumeUnavailable


def light(**kw):
    base = dict(enabled=True, brightness=50, pattern=17, dynamics=2, element=1,
                pattern_brightness={16: 60, 17: 50},
                colors={17: (0xc0, 1, 2, 3)})
    base.update(kw)
    return Lighting(**base)


class TransportValidationTest(unittest.TestCase):
    def test_invalid_setter_values_rejected_without_writes(self):
        async def run():
            session = AuraSession()
            session.light = light()
            writes = []

            class Client:
                is_connected = True
                async def write_gatt_char(self, *a, **k):
                    writes.append(a)
            session.client = Client()
            for coro in (session.set_brightness(True), session.set_brightness(50.5),
                         session.set_brightness(101), session.set_dynamics(True),
                         session.set_element(0), session.set_switch('yes'),
                         session.set_pattern(True), session.set_standby(False),
                         session.set_standby(600.0), session.set_standby(123),
                         session.set_color(17, (0xc0, 1.5, 2, 3)),
                         session.set_color(17, 'red')):
                with self.assertRaises(ValueError):
                    await coro
            self.assertEqual(writes, [])
        asyncio.run(run())

    def test_request_without_connection_is_clear_error(self):
        with self.assertRaises(RuntimeError):
            asyncio.run(AuraSession().request(b'\xaa\x31\x00', 0x32))

    def test_equalizer_rejects_non_numeric_gains(self):
        async def run():
            session = AuraSession()
            session.equalizer_payload = bytes([0, 0xc2, 1]) + b'\x00' * 17
            with self.assertRaises(ValueError):
                await session.set_equalizer(['loud'])
            with self.assertRaises(ValueError):
                await session.set_equalizer([math.nan])
        asyncio.run(run())

    def _fake_ble(self, connect_error=None):
        events = []

        class Scanner:
            def __init__(self, detection_callback=None):
                self.callback = detection_callback
            async def start(self):
                events.append('scan_start')
                class Ad:
                    service_data = {'0000fddf-0000': transport.PID + b'\x00' * 9 + b'\x01\x02\x03\x04\x05\x06'}
                self.callback(object(), Ad())
            async def stop(self):
                events.append('scan_stop')

        class Client:
            def __init__(self, device, timeout=None):
                self.is_connected = False
                self.notify = None
            async def connect(self):
                if connect_error:
                    raise connect_error
                self.is_connected = True
                events.append('connect')
            async def start_notify(self, _uuid, callback):
                self.notify = callback
            async def write_gatt_char(self, _uuid, command, response=False):
                def tlv(tag, value):
                    return bytes([tag, len(value)]) + value
                data = b''.join([tlv(0x99, b'\x01'), tlv(0x45, b'\x32'),
                                 tlv(0x4f, b'\x11'), tlv(0x4d, b'\x02'),
                                 tlv(0x4b, b'\x01'), tlv(0x4c, bytes([16, 60])),
                                 tlv(0x4c, bytes([17, 50]))])
                self.notify(None, bytes([0xaa, 0x32, len(data) + 1, 0]) + data)
            async def stop_notify(self, _uuid):
                events.append('stop_notify')
            async def disconnect(self):
                self.is_connected = False
                events.append('disconnect')
        return Scanner, Client, events

    def test_connect_stops_scanner_and_close_resets(self):
        Scanner, Client, events = self._fake_ble()
        async def run():
            session = AuraSession()
            with patch.object(transport, 'BleakScanner', Scanner), \
                    patch.object(transport, 'BleakClient', Client), \
                    patch.object(transport, 'paired_classic_address',
                                 return_value=b'\x01\x02\x03\x04\x05\x06'):
                await session.connect()
                self.assertEqual(session.light.pattern, 17)
                self.assertIn('scan_stop', events)
                await session.close()
                self.assertIsNone(session.client)
                await session.close()  # idempotent
        asyncio.run(run())

    def test_connect_failure_cleans_up_scanner_and_client(self):
        Scanner, Client, events = self._fake_ble(RuntimeError('ble down'))
        async def run():
            session = AuraSession()
            with patch.object(transport, 'BleakScanner', Scanner), \
                    patch.object(transport, 'BleakClient', Client), \
                    patch.object(transport, 'paired_classic_address',
                                 return_value=b'\x01\x02\x03\x04\x05\x06'):
                with self.assertRaises(RuntimeError):
                    await session.connect()
            self.assertIn('scan_stop', events)
            self.assertIsNone(session.client)
            self.assertIsNone(session.scanner)
        asyncio.run(run())


class VolumeFailureTest(unittest.TestCase):
    def test_nan_scalar_and_endpoint_errors_are_unavailable(self):
        class Endpoint:
            def GetMasterVolumeLevelScalar(self):
                return math.nan
            def GetMute(self):
                return 0
        class Device:
            FriendlyName = 'Aura Studio 5'
            state = 1
            EndpointVolume = Endpoint()
        with self.assertRaises(VolumeUnavailable):
            ComputerVolume(lambda: [Device()]).read()

        class BrokenEndpoint:
            def GetMasterVolumeLevelScalar(self):
                raise OSError('com gone')
            def GetMute(self):
                return 0
        Device.EndpointVolume = BrokenEndpoint()
        with self.assertRaises(VolumeUnavailable):
            ComputerVolume(lambda: [Device()]).read()
        with self.assertRaises(VolumeUnavailable):
            ComputerVolume(lambda: (_ for _ in ()).throw(OSError('x'))).read()

    def test_readback_mismatch_is_reported(self):
        class Endpoint:
            scalar = 0.4
            def GetMasterVolumeLevelScalar(self):
                return self.scalar
            def SetMasterVolumeLevelScalar(self, value, _ctx):
                pass  # device ignores the write
            def GetMute(self):
                return 0
            def SetMute(self, value, _ctx):
                pass
        class Device:
            FriendlyName = 'Aura Studio 5'
            state = 1
            EndpointVolume = Endpoint()
        with self.assertRaises(RuntimeError):
            ComputerVolume(lambda: [Device()]).set_percent(90)
        with self.assertRaises(RuntimeError):
            ComputerVolume(lambda: [Device()]).set_muted(True)


class SnapshotPartialTest(unittest.TestCase):
    class Session:
        def __init__(self, fail=()):
            self.light = light(enabled=False, brightness=20, pattern=16,
                               dynamics=1, element=2,
                               colors={16: (0xc0, 9, 9, 9), 17: (0xc0, 1, 2, 3)})
            self.fail = set(fail)
            self.calls = []
        def _do(self, name, **changes):
            self.calls.append(name)
            if name in self.fail:
                raise RuntimeError(name + ' nack')
            self.light = replace(self.light, **changes)
            return self.light
        async def set_pattern(self, p):
            return self._do('pattern', pattern=p)
        async def set_color(self, p, c):
            colors = dict(self.light.colors); colors[p] = tuple(c)
            return self._do('color', colors=colors)
        async def set_brightness(self, v):
            return self._do('brightness', brightness=v)
        async def set_dynamics(self, v):
            return self._do('dynamics', dynamics=v)
        async def set_element(self, v):
            return self._do('element', element=v)
        async def set_switch(self, v):
            return self._do('switch', enabled=v)
        async def read_equalizer(self):
            return [(125, 0.0, 1, 1.0)]
        async def set_equalizer(self, gains):
            self.calls.append('equalizer')
            if 'equalizer' in self.fail:
                raise RuntimeError('eq nack')
            return [(125, gains[0], 1, 1.0)]
        async def set_standby(self, seconds):
            self.calls.append('standby')
            if 'standby' in self.fail:
                raise RuntimeError('standby nack')
            return seconds, seconds
        async def refresh(self):
            return self.light

    def snap(self, **kw):
        base = dict(enabled=True, brightness=64, pattern=17, dynamics=2,
                    element=1, color=(0xc0, 10, 20, 30),
                    equalizer_gains=(1.5,), standby_seconds=3600)
        base.update(kw)
        return snapshot_module.Snapshot(**base)

    def test_one_failure_does_not_strand_the_rest(self):
        session = self.Session(fail={'brightness', 'equalizer'})
        with self.assertRaises(RuntimeError) as ctx:
            asyncio.run(snapshot_module.restore(session, self.snap()))
        message = str(ctx.exception)
        self.assertIn('亮度', message)
        self.assertIn('均衡器', message)
        # Fields after the failures were still attempted and applied.
        self.assertEqual(session.light.pattern, 17)
        self.assertTrue(session.light.enabled)
        self.assertIn('standby', session.calls)

    def test_missing_and_invalid_captured_values_warn_not_abort(self):
        session = self.Session()
        result = asyncio.run(snapshot_module.restore(
            session, self.snap(equalizer_gains=(), standby_seconds=123,
                               dynamics=9)))
        warnings = '；'.join(result['warnings'])
        self.assertIn('未读到均衡器', warnings)
        self.assertIn('自动待机', warnings)
        self.assertIn('动态强度', warnings)
        self.assertTrue(result['confirmed'])

    def test_capture_without_light_and_restore_without_session(self):
        with self.assertRaises(ValueError):
            snapshot_module.capture(None)
        with self.assertRaises(RuntimeError):
            asyncio.run(snapshot_module.restore(None, self.snap()))


class ControlAndScenesTest(unittest.TestCase):
    def test_apply_scene_reports_partial_application(self):
        class Speaker:
            def __init__(self):
                self.light = light()
            async def set_brightness(self, v):
                self.light = replace(self.light, brightness=v)
            async def set_dynamics(self, v):
                raise RuntimeError('nack')
        async def run():
            speaker = Speaker()
            with self.assertRaises(RuntimeError) as ctx:
                await control.apply_scene(speaker, {'brightness': 80, 'dynamics': 3})
            self.assertIn('只应用了一部分', str(ctx.exception))
            self.assertIn('亮度', str(ctx.exception))
            with self.assertRaises(RuntimeError):
                await control.apply_scene(None, {'brightness': 1})
        asyncio.run(run())

    def test_preferences_reject_bool_and_bad_types(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'prefs.json'
            path.write_text(json.dumps({'version': 1, 'songs': {'a': True}}))
            with self.assertRaises(ValueError):
                scenes.load_preferences(path)
            with self.assertRaises(ValueError):
                scenes.remember_song(None, 'x', 1, path)
            with self.assertRaises(ValueError):
                scenes.suggest(None)


class MusicMonitorTest(unittest.TestCase):
    def test_nan_samples_and_bad_interval(self):
        import numpy as np
        result = music.features(np.full((4000, 2), np.nan))
        self.assertEqual(result['level'], 0.0)
        self.assertIsNone(music.estimate_bpm([0.5] * 100, interval=0))
        with self.assertRaises(ValueError):
            music.features(np.zeros(100), sample_rate=0)

    def test_restart_does_not_revive_old_thread(self):
        monitor = music.MediaMonitor(lambda data: None)
        monitor.start()
        first_event = monitor.stop_event
        monitor.stop()
        monitor.start()
        # The old run keeps its own (set) event; only the new run lives.
        self.assertTrue(first_event.is_set())
        self.assertIsNot(monitor.stop_event, first_event)
        self.assertFalse(monitor.stop_event.is_set())
        monitor.stop()
        monitor.thread.join(timeout=2)


class BridgeCallTest(unittest.TestCase):
    def test_malformed_endpoint_and_result(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'bridge.json'
            with patch('bridge.endpoint_file', return_value=path):
                path.write_text(json.dumps({'port': True, 'token': 'x'}))
                self.assertIsNone(bridge.call('scene', {}))
                path.write_text(json.dumps({'port': 9, 'token': ''}))
                self.assertIsNone(bridge.call('scene', {}))
                server = bridge.Bridge(lambda request: {'ok': True})
                try:
                    self.assertEqual(bridge.call('scene', {}), {'ok': True})
                    server.close()
                    server.close()  # idempotent
                finally:
                    server.close()


class MCPToolsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import mcp_server
        cls.mcp = mcp_server

    def run_tool(self, coro):
        return asyncio.run(coro)

    def test_tool_list_matches_docs(self):
        tools = self.run_tool(self.mcp.mcp.list_tools())
        names = {tool.name for tool in tools}
        docs = (Path(__file__).parent.parent / 'docs' / 'MCP.md').read_text(encoding='utf-8')
        documented = set(re.findall(r'`([a-z_]+)`', docs))
        self.assertEqual(names - documented, set())
        self.assertEqual(len(names), 13)

    def test_invalid_arguments_fail_before_any_write(self):
        mcp = self.mcp
        calls = []
        with patch.object(mcp.bridge, 'call',
                          side_effect=lambda *a: calls.append(a) or {'confirmed': True}):
            for coro in (mcp.set_lighting(color_hex=123),
                         mcp.set_lighting(brightness=True),
                         mcp.set_lighting(enabled='yes'),
                         mcp.set_lighting(),
                         mcp.set_computer_volume(percent=50, muted='yes'),
                         mcp.set_computer_volume(percent=50.5),
                         mcp.set_computer_volume(),
                         mcp.set_equalizer(['a'] * 7),
                         mcp.set_equalizer([0] * 6),
                         mcp.apply_equalizer_preset('nope'),
                         mcp.set_auto_standby(False),
                         mcp.set_auto_standby(15),
                         mcp.show_agent_status(['working']),
                         mcp.set_automatic_mode('party')):
                with self.assertRaises((ValueError, TypeError)):
                    self.run_tool(coro)
        self.assertEqual(calls, [])

    def test_desktop_not_connected_falls_back_to_direct(self):
        mcp = self.mcp

        class FakeSession:
            def __init__(self):
                self.light = light()
                self.calls = []
            async def connect(self):
                pass
            async def close(self):
                pass
            async def read_equalizer(self):
                raise RuntimeError('eq unreadable')
            async def read_standby(self):
                return 600, 600
            async def set_brightness(self, v):
                self.calls.append(v)
                self.light = replace(self.light, brightness=v)
        created = []
        def factory():
            session = FakeSession()
            created.append(session)
            return session
        with patch.object(mcp.bridge, 'call',
                          side_effect=RuntimeError('请先在桌面应用连接音响')), \
                patch.object(mcp, 'AuraSession', factory):
            status = self.run_tool(mcp.speaker_status())
            # Partial status: lighting + standby survive an EQ failure.
            self.assertEqual(status['auto_standby_seconds'], 600)
            self.assertEqual(status['equalizer'], [])
            self.assertTrue(status['warnings'])
            result = self.run_tool(mcp.set_lighting(brightness=33))
            self.assertTrue(result['confirmed'])
            self.assertEqual(created[-1].calls, [33])

    def test_works_offline_and_case_insensitive_play_lookup(self):
        mcp = self.mcp
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {'LOCALAPPDATA': folder}):
                saved = self.run_tool(mcp.save_lighting_work(
                    'Night', [{'seconds': 4, 'scene': {'brightness': 30}}]))
                self.assertTrue(saved['saved'])
                with self.assertRaises(ValueError):
                    self.run_tool(mcp.save_lighting_work(
                        'night', [{'seconds': 4, 'scene': {'brightness': 30}}]))
                listed = self.run_tool(mcp.list_lighting_works())
                self.assertEqual(listed['works'][0]['name'], 'Night')
                with patch.object(mcp.bridge, 'call', return_value={'started': True}):
                    played = self.run_tool(mcp.play_lighting_work('night'))
                self.assertTrue(played['started'])
                with patch.object(mcp.bridge, 'call', return_value=None):
                    with self.assertRaises(RuntimeError):
                        self.run_tool(mcp.play_lighting_work('Night'))
                    with self.assertRaises(RuntimeError):
                        self.run_tool(mcp.studio_status())
                    with self.assertRaises(RuntimeError):
                        self.run_tool(mcp.set_automatic_mode('music'))


class WorkerLifecycleTest(unittest.TestCase):
    def fake_session_class(self, connected=True):
        events = []
        class FakeSession:
            def __init__(self, emit):
                self.emit = emit
                self.light = light()
                self.equalizer_payload = bytes([0])
                class Client:
                    is_connected = connected
                self.client = Client()
            async def connect(self):
                events.append('connect')
                self.emit('light', self.light)
            async def read_equalizer(self):
                return [(125, 0.0, 1, 1.0)]
            async def read_standby(self):
                return 600, 600
            async def close(self):
                events.append('close')
        return FakeSession, events

    def test_cancel_before_start_never_connects(self):
        import main
        FakeSession, events = self.fake_session_class()
        with patch.object(main, 'AuraSession', FakeSession):
            worker = main.Worker()
            worker.shutdown()
            worker.start()
            self.assertTrue(worker.wait(5000))
        self.assertNotIn('connect', events)

    def test_pending_future_completed_on_disconnect(self):
        import main
        FakeSession, _events = self.fake_session_class()
        with patch.object(main, 'AuraSession', FakeSession):
            worker = main.Worker()
            worker.start()
            deadline = time.monotonic() + 5
            while not worker.session_ready and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(worker.session_ready)
            worker.send('stop')
            future = concurrent.futures.Future()
            worker.send('scene', {'brightness': 10}, future)
            self.assertTrue(worker.wait(5000))
        with self.assertRaises(RuntimeError):
            future.result(timeout=1)


class WindowAuditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from PySide6.QtCore import QSettings
        import main
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'LOCALAPPDATA': self.temp.name})
        self.env.start()
        settings = QSettings(os.path.join(self.temp.name, 'settings.ini'),
                             QSettings.IniFormat)
        from volume import VolumeState
        self.volume_state = VolumeState('Aura Studio 5', 40, False)
        self.volume_calls = []
        self.volume_fail = False
        self.volume_delay = 0
        outer = self

        class Controller:
            def read(self):
                return outer.volume_state
            def set_percent(self, percent):
                if outer.volume_delay:
                    time.sleep(outer.volume_delay)
                outer.volume_calls.append(('percent', percent))
                if outer.volume_fail:
                    raise RuntimeError('write failed')
                outer.volume_state = VolumeState('Aura Studio 5', percent, False)
                return outer.volume_state
            def set_muted(self, muted):
                outer.volume_calls.append(('muted', muted))
                if outer.volume_fail:
                    raise RuntimeError('write failed')
                outer.volume_state = VolumeState(
                    'Aura Studio 5', outer.volume_state.percent, muted)
                return outer.volume_state
        self.window = main.MainWindow(settings=settings,
                                      volume_controller=Controller())
        self.window.show()
        self._wait_volume()

    def tearDown(self):
        self.window.close()
        self.app.processEvents()
        self.env.stop()
        self.temp.cleanup()

    def _wait_volume(self):
        deadline = time.monotonic() + 5
        while self.window.volume_task is not None and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.app.processEvents()

    def test_volume_write_queued_not_dropped(self):
        self.volume_delay = 0.4
        self.window.set_volume_percent(50)
        self.window.set_volume_percent(70)  # while first is running
        self._wait_volume()
        self.assertEqual(self.volume_calls,
                         [('percent', 50), ('percent', 70)])
        self.assertEqual(self.window.volume_value.text(), '70%')

    def test_volume_failure_restores_last_confirmed_state(self):
        self.volume_fail = True
        self.window.volume_mute.setChecked(True)
        self.window.set_volume_muted(True)
        self._wait_volume()
        self.assertFalse(self.window.volume_mute.isChecked())
        self.assertEqual(self.window.volume_mute.text(), '静音')
        self.assertEqual(self.window.volume_value.text(), '40%')

    def test_disconnect_forgets_session_state(self):
        window = self.window
        window.on_event('connected', None)
        window.on_event('light', light())
        window.on_event('equalizer', [(125 * 2 ** i, 1.0, 1, 1.0) for i in range(7)])
        self.assertTrue(window.eq_loaded)
        window.on_event('disconnected', None)
        self.assertFalse(window.eq_loaded)
        self.assertIsNone(window.current)
        self.assertFalse(window.eq_sliders[0].isEnabled())
        self.assertEqual(window.device_light_value.text(), '连接后读取')

    def test_corrupt_saved_presets_clear_stale_combo(self):
        import presets
        with patch.object(presets, 'load',
                          return_value=[{'name': '夜间', 'gains': [0] * 7}]):
            self.window.load_saved_presets()
        self.assertEqual(self.window.saved_combo.count(), 2)
        with patch.object(presets, 'load', side_effect=ValueError('corrupt')):
            self.window.load_saved_presets()
        self.assertEqual(self.window.saved_combo.count(), 1)
        self.assertFalse(self.window.saved_delete.isEnabled())

    def test_studio_snapshot_kept_across_mode_switch_and_double_start(self):
        studio = self.window.studio
        studio.update_light(light(brightness=50))
        studio.set_connected(True)

        class FakeMonitor:
            def __init__(self, *args):
                self.started = False
            def start(self):
                self.started = True
            def stop(self):
                self.started = False
        with patch('studio.music.AudioMonitor', FakeMonitor), \
                patch('studio.music.MediaMonitor', FakeMonitor):
            studio.start_music()
            first_audio = studio.audio
            self.assertEqual(studio.snapshot['brightness'], 50)
            # Light changed by music mode; starting again / switching to
            # screen must keep the original pre-automatic snapshot.
            studio.update_light(light(brightness=90))
            studio.start_music()
            self.assertIs(studio.audio, first_audio)
            studio.toggle_screen()
            self.assertTrue(studio.screen_running)
            self.assertEqual(studio.snapshot['brightness'], 50)
            studio.stop_all()
            self.assertTrue(studio.restore_button.isEnabled())

    def test_music_start_failure_stops_cleanly(self):
        studio = self.window.studio
        studio.set_connected(True)
        with patch('studio.music.AudioMonitor',
                   side_effect=RuntimeError('no device')):
            studio.start_music()
        self.assertFalse(studio.running)
        self.assertIn('无法开启音乐随动', studio.music_status.text())
        self.assertEqual(studio.music_button.text(), '开启音乐随动')

    def test_workshop_suggest_reloads_same_preset_and_labels_mode(self):
        studio = self.window.studio
        studio.scene_combo.setCurrentText('暖金时刻')
        studio.edit_brightness.setValue(99)
        studio.prompt.setText('')
        studio.suggest()
        self.assertEqual(studio.edit_brightness.value(), 42)
        studio.edit_mode.setCurrentIndex(studio.edit_mode.findData('ocean'))
        studio.add_step()
        self.assertIn('海洋', studio.step_list.item(0).text())
        # Empty-state actions stay disabled, save needs a name.
        studio.clear_steps()
        self.assertFalse(studio.save_work_button.isEnabled())
        self.assertFalse(studio.export_draft_button.isEnabled())

    def test_workshop_export_import_roundtrip_and_bad_file(self):
        studio = self.window.studio
        studio.add_step()
        studio.work_name.setText('海边')
        target = os.path.join(self.temp.name, 'work.json')
        with patch('studio.QFileDialog.getSaveFileName',
                   return_value=(target, '')):
            studio.export_draft()
        self.assertTrue(os.path.exists(target))
        with patch('studio.QFileDialog.getOpenFileName',
                   return_value=(target, '')):
            studio.import_work()
        self.assertEqual(studio.work_combo.currentText(), '海边')
        # Re-importing the same name is refused with a warning, not a crash.
        with patch('studio.QFileDialog.getOpenFileName',
                   return_value=(target, '')), \
                patch('studio.QMessageBox.warning') as warning:
            studio.import_work()
        self.assertTrue(warning.called)

    def test_schedule_for_missing_work_not_shown_enabled(self):
        studio = self.window.studio
        studio.settings.setValue('schedule_enabled', True)
        studio.settings.setValue('schedule_work', '不存在的作品')
        studio.restore_settings()
        self.assertFalse(studio.schedule.isChecked())

    def test_delete_scheduled_work_turns_plan_off(self):
        studio = self.window.studio
        work = {'name': '夜灯', 'steps': [{'seconds': 4, 'scene': {'brightness': 30}}]}
        scenes.store([work])
        studio.reload_works()
        studio.work_combo.setCurrentIndex(1)
        studio.schedule.setChecked(True)
        from PySide6.QtWidgets import QMessageBox
        with patch('studio.QMessageBox.question', return_value=QMessageBox.Yes):
            studio.delete_work()
        self.assertFalse(studio.schedule.isChecked())
        self.assertIn('每日计划已关闭', studio.operation.text())
        self.assertEqual(scenes.load(), [])


if __name__ == '__main__':
    unittest.main()


class TransportAckTest(unittest.TestCase):
    def test_setters_require_ack_and_readback(self):
        async def run():
            session = AuraSession()
            session.light = light()
            replies = []

            def ack_frame():
                return bytes([0xaa, 0x00, 2, 0x33, 0])

            def light_reply(**changes):
                state = replace(session.light, **changes)
                session.light = state
                return state

            async def fake_request(command, reply_id):
                if reply_id == 0x32:
                    return 'refresh-marker'
                return ack_frame()

            session.request = fake_request
            # set_fields path: brightness write succeeds only if the
            # refreshed state equals the requested value.
            async def refresh_changed():
                session.light = replace(session.light, brightness=77)
                return session.light
            session.refresh = refresh_changed
            state = await session.set_brightness(77)
            self.assertEqual(state.brightness, 77)
            async def refresh_unchanged():
                return session.light
            session.refresh = refresh_unchanged
            with self.assertRaises(RuntimeError):
                await session.set_brightness(10)
            # Bad ack -> not confirmed.
            async def bad_ack(command, reply_id):
                return bytes([0xaa, 0x00, 2, 0x99, 0])
            session.request = bad_ack
            with self.assertRaises(RuntimeError):
                await session.set_brightness(10)
            # Standby: unsupported values rejected, valid value round-trips.
            session.request = fake_request
            async def standby_request(command, reply_id):
                if reply_id == 0x00:
                    return bytes([0xaa, 0x00, 2, 0xba, 0])
                import struct as _s
                return bytes([0xaa, 0xb9, 4]) + _s.pack('<HH', 600, 600)
            session.request = standby_request
            setting, _ = await session.set_standby(600)
            self.assertEqual(setting, 600)
            with self.assertRaises(ValueError):
                await session.set_standby(300)
        asyncio.run(run())


class MCPExtraToolsTest(unittest.TestCase):
    def test_remaining_tools_route_and_fail_cleanly(self):
        import mcp_server as mcp
        routed = []

        def fake_call(action, payload=None, timeout=45):
            routed.append((action, payload))
            return {'confirmed': True, 'action': action}
        with patch.object(mcp.bridge, 'call', side_effect=fake_call):
            self.assertTrue(asyncio.run(mcp.set_equalizer([0] * 7))['confirmed'])
            self.assertTrue(asyncio.run(
                mcp.apply_equalizer_preset('bass'))['confirmed'])
            self.assertTrue(asyncio.run(mcp.set_auto_standby(60))['confirmed'])
            self.assertTrue(asyncio.run(
                mcp.show_agent_status('done'))['confirmed'])
            self.assertTrue(asyncio.run(mcp.studio_status())['confirmed'])
            self.assertTrue(asyncio.run(
                mcp.set_automatic_mode('stop'))['confirmed'])
        actions = [action for action, _ in routed]
        self.assertEqual(actions, ['equalizer', 'equalizer', 'standby',
                                   'scene', 'studio_state', 'automatic_stop'])

        class FakeVolume:
            def __init__(self):
                from volume import VolumeState
                self.state = VolumeState('Aura Studio 5', 30, False)
            def read(self):
                return self.state
            def set_percent(self, percent):
                from volume import VolumeState
                self.state = VolumeState('Aura Studio 5', percent, self.state.muted)
                return self.state
            def set_muted(self, muted):
                from volume import VolumeState
                self.state = VolumeState('Aura Studio 5', self.state.percent, muted)
                return self.state
        with patch.object(mcp, 'ComputerVolume', FakeVolume):
            status = asyncio.run(mcp.computer_volume_status())
            self.assertEqual(status['percent'], 30)
            result = asyncio.run(mcp.set_computer_volume(percent=45, muted=True))
            self.assertEqual((result['percent'], result['muted']), (45, True))


class StudioModeFailureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from PySide6.QtCore import QSettings
        import main
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'LOCALAPPDATA': self.temp.name})
        self.env.start()
        settings = QSettings(os.path.join(self.temp.name, 's.ini'),
                             QSettings.IniFormat)
        self.window = main.MainWindow(settings=settings)
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.close()
        self.app.processEvents()
        self.env.stop()
        self.temp.cleanup()

    def test_screen_mode_stops_when_no_color_capable_pattern(self):
        studio = self.window.studio
        studio.update_light(light(colors={17: (1,)}))
        studio.set_connected(True)
        studio.toggle_screen()
        self.assertTrue(studio.screen_running)
        studio.tick()
        self.assertFalse(studio.screen_running)
        self.assertIn('未报告支持自定义颜色', studio.screen_status.text())

    def test_audio_error_stops_music(self):
        studio = self.window.studio
        studio.set_connected(True)
        studio.running = True
        studio.on_error('no default output')
        self.assertFalse(studio.running)
        self.assertIn('无法分析所选声音来源', studio.music_status.text())

    def test_invalid_bridge_payload_does_not_stop_automatic_mode(self):
        studio = self.window.studio
        studio.running = True
        self.window.worker = object()
        self.window.is_connected = True
        for action, payload in (('scene', {'brightness': True}),
                                ('scene', {'mode': 'nope'}),
                                ('equalizer', [0] * 3),
                                ('equalizer', [float('nan')] * 7),
                                ('standby', 300),
                                ('play_work', {'name': 'x', 'steps': []})):
            with self.assertRaises(ValueError):
                self.window.bridge_dispatch({'action': action, 'payload': payload})
            self.assertTrue(studio.running)

    def test_work_playback_advances_and_completes(self):
        studio = self.window.studio
        actions = []

        class Worker:
            def send(self, action, value=None, future=None):
                actions.append((action, value))
        self.window.worker = Worker()
        self.window.is_connected = True
        studio.set_connected(True)
        studio.play([{'seconds': 2, 'scene': {'brightness': 30}},
                     {'seconds': 2, 'scene': {'brightness': 40}}])
        self.assertEqual(len(actions), 1)
        studio.busy = False  # the fake worker never emits busy events
        studio.scene_result({'warnings': []})
        studio.deadline = 0
        studio.tick()
        self.assertEqual(len(actions), 2)
        studio.busy = False
        studio.scene_result({'warnings': []})
        studio.deadline = 0
        studio.tick()
        self.assertEqual(studio.play_steps, [])
        self.assertIn('播放完成', studio.operation.text())
