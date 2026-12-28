import asyncio
import os
import re
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from design import STYLE
import snapshot as snapshot_module
from transport import Lighting
from volume import ComputerVolume, VolumeUnavailable, is_aura_studio_5_name, select_aura_device


class FakeEndpointVolume:
    def __init__(self, percent=40, muted=False):
        self.scalar = percent / 100.0
        self.muted = muted

    def GetMasterVolumeLevelScalar(self):
        return self.scalar

    def SetMasterVolumeLevelScalar(self, value, _context):
        self.scalar = value

    def GetMute(self):
        return 1 if self.muted else 0

    def SetMute(self, value, _context):
        self.muted = bool(value)


class FakeDevice:
    def __init__(self, name, percent=40, muted=False, state=1):
        self.FriendlyName = name
        self.state = state
        self.EndpointVolume = FakeEndpointVolume(percent, muted)


class VolumeTests(unittest.TestCase):
    def test_name_matching_is_specific(self):
        self.assertTrue(is_aura_studio_5_name('Aura Studio 5'))
        self.assertTrue(is_aura_studio_5_name('Speakers (Aura-Studio-5)'))
        self.assertFalse(is_aura_studio_5_name('Aura Studio 4'))
        self.assertFalse(is_aura_studio_5_name('Headphones'))
        self.assertFalse(is_aura_studio_5_name(None))

    def test_selects_only_active_aura_endpoint(self):
        headphones = FakeDevice('Headphones', percent=10)
        inactive = FakeDevice('Aura Studio 5', percent=20, state=2)
        aura = FakeDevice('Speakers (Aura Studio 5)', percent=40)
        self.assertIs(select_aura_device([headphones, inactive, aura]), aura)
        self.assertIsNone(select_aura_device([headphones, inactive]))

    def test_read_set_percent_and_mute_with_readback(self):
        aura = FakeDevice('Aura Studio 5', percent=40, muted=True)
        other = FakeDevice('Headphones', percent=10)
        controller = ComputerVolume(lambda: [other, aura])
        self.assertEqual(controller.read().percent, 40)
        state = controller.set_percent(65)
        self.assertEqual((state.percent, state.muted), (65, False))
        self.assertEqual(other.EndpointVolume.scalar, 0.10)
        self.assertTrue(controller.set_muted(True).muted)
        self.assertFalse(controller.set_muted(False).muted)

    def test_unavailable_and_invalid_percent(self):
        controller = ComputerVolume(lambda: [FakeDevice('Headphones')])
        with self.assertRaises(VolumeUnavailable):
            controller.read()
        aura = ComputerVolume(lambda: [FakeDevice('Aura Studio 5')])
        for value in (-1, 101, True, 1.5):
            with self.assertRaises(ValueError):
                aura.set_percent(value)


class FakeSession:
    def __init__(self):
        self.light = Lighting(
            enabled=False, brightness=20, pattern=17, dynamics=1, element=1,
            pattern_brightness={16: 60, 17: 25},
            colors={16: (0xc0, 1, 2, 3), 17: (0xc0, 9, 9, 9)})
        self.eq_gains = [1.0] * 7
        self.standby = 600
        self.calls = []

    def _replace(self, **changes):
        values = dict(
            enabled=self.light.enabled, brightness=self.light.brightness,
            pattern=self.light.pattern, dynamics=self.light.dynamics,
            element=self.light.element,
            pattern_brightness=self.light.pattern_brightness,
            colors=self.light.colors)
        values.update(changes)
        self.light = Lighting(**values)
        return self.light

    async def set_pattern(self, pattern):
        self.calls.append(('pattern', pattern)); return self._replace(pattern=pattern)

    async def set_color(self, pattern, color):
        self.calls.append(('color', pattern, color))
        colors = dict(self.light.colors); colors[pattern] = tuple(color)
        return self._replace(colors=colors)

    async def set_brightness(self, value):
        self.calls.append(('brightness', value)); return self._replace(brightness=value)

    async def set_dynamics(self, value):
        self.calls.append(('dynamics', value)); return self._replace(dynamics=value)

    async def set_element(self, value):
        self.calls.append(('element', value)); return self._replace(element=value)

    async def set_switch(self, value):
        self.calls.append(('switch', value)); return self._replace(enabled=bool(value))

    async def read_equalizer(self):
        return [(125 * (2 ** i), gain, 1, 1.0) for i, gain in enumerate(self.eq_gains)]

    async def set_equalizer(self, gains):
        self.calls.append(('equalizer', list(gains))); self.eq_gains = list(gains)
        return await self.read_equalizer()

    async def set_standby(self, seconds):
        self.calls.append(('standby', seconds)); self.standby = seconds
        return seconds, seconds

    async def refresh(self):
        return self.light


class SnapshotTests(unittest.TestCase):
    def test_capture_and_restore_connection_state(self):
        original = Lighting(
            enabled=True, brightness=64, pattern=16, dynamics=2, element=3,
            pattern_brightness={16: 60, 17: 25},
            colors={16: (0xc0, 10, 20, 30)})
        bands = [(125, -1.0, 1, 1.0), (250, 0.5, 1, 1.0)]
        snap = snapshot_module.capture(original, bands, 3600)
        session = FakeSession()
        result = asyncio.run(snapshot_module.restore(session, snap))
        self.assertTrue(result['confirmed'])
        self.assertEqual(session.light.enabled, True)
        self.assertEqual(session.light.brightness, 64)
        self.assertEqual(session.light.pattern, 16)
        self.assertEqual(session.light.dynamics, 2)
        self.assertEqual(session.light.element, 3)
        self.assertEqual(session.light.colors[16], (0xc0, 10, 20, 30))
        self.assertEqual(session.eq_gains, [-1.0, 0.5])
        self.assertEqual(session.standby, 3600)


class ButtonStyleTests(unittest.TestCase):
    def test_no_pushbutton_state_changes_border_width(self):
        widths = set()
        for line in STYLE.splitlines():
            if 'QPushButton' in line:
                widths.update(re.findall(r'border:(\d+)px', line))
        self.assertEqual(widths, {'1'})

    def test_checked_buttons_keep_base_font_weight(self):
        for selector in ('QPushButton#nav:checked', 'QPushButton#outline:checked',
                         'QPushButton#pattern:checked'):
            line = next(item for item in STYLE.splitlines() if selector in item)
            self.assertIn('font-weight:500', line)


class FakeVolumeController:
    def __init__(self):
        from volume import VolumeState
        self.state = VolumeState('Aura Studio 5', 40, False)
        self.calls = []

    def read(self):
        return self.state

    def set_percent(self, percent):
        from volume import VolumeState
        self.calls.append(('percent', percent))
        self.state = VolumeState(self.state.device_name, percent, False)
        return self.state

    def set_muted(self, muted):
        from volume import VolumeState
        self.calls.append(('muted', muted))
        self.state = VolumeState(self.state.device_name, self.state.percent, muted)
        return self.state


class MainWindowVolumeAndGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import tempfile
        from PySide6.QtCore import QSettings
        import main
        self.temp = tempfile.TemporaryDirectory()
        settings = QSettings(os.path.join(self.temp.name, 'settings.ini'),
                             QSettings.IniFormat)
        self.controller = FakeVolumeController()
        self.window = main.MainWindow(settings=settings,
                                      volume_controller=self.controller)
        self.window.show()
        self._wait_volume()

    def tearDown(self):
        self.window.close()
        self.app.processEvents()
        self.temp.cleanup()

    def _wait_volume(self):
        import time
        deadline = time.monotonic() + 4
        while self.window.volume_task is not None and time.monotonic() < deadline:
            self.app.processEvents(); time.sleep(0.01)
        self.app.processEvents()

    def test_volume_ui_reads_and_writes_matching_endpoint(self):
        self.assertTrue(self.window.volume_slider.isEnabled())
        self.assertEqual(self.window.volume_slider.value(), 40)
        self.window.volume_slider.setValue(55)
        self.window.volume_slider.sliderReleased.emit()
        self._wait_volume()
        self.assertIn(('percent', 55), self.controller.calls)
        self.assertEqual(self.window.volume_value.text(), '55%')
        self.window.volume_mute.click()
        self._wait_volume()
        self.assertIn(('muted', True), self.controller.calls)
        self.assertEqual(self.window.volume_mute.text(), '取消静音')

    def test_checked_and_focused_buttons_do_not_change_size(self):
        self.window.navigate(0)
        self.app.processEvents()
        buttons = list(self.window.patterns.values()) + \
            list(self.window.speed_buttons.values()) + \
            list(self.window.area_buttons.values())
        before = [(button.width(), button.height()) for button in buttons]
        for button in buttons:
            button.setChecked(True)
            button.setFocus()
            self.app.processEvents()
            button.setChecked(False)
        after = [(button.width(), button.height()) for button in buttons]
        self.assertEqual(before, after)

    def test_studio_restore_button_and_initial_operation_text(self):
        studio = self.window.studio
        self.assertFalse(studio.restore_button.isEnabled())
        self.assertEqual(studio.operation.text(), '等待你的灵感')
        from transport import Lighting
        studio.update_light(Lighting(True, 50, 17, 2, 1, {17: 50},
                                     {17: (0xc0, 1, 2, 3)}))
        studio.set_connected(True)
        studio.capture_snapshot()
        self.assertTrue(studio.restore_button.isEnabled())
        studio.set_connected(False)
        self.assertFalse(studio.restore_button.isEnabled())

    def test_workshop_steps_renumber_and_color_is_visible(self):
        studio = self.window.studio
        self.assertIn('#', studio.edit_color.text())
        for _ in range(3):
            studio.add_step()
        studio.step_list.setCurrentRow(0)
        studio.remove_step()
        labels = [studio.step_list.item(i).text() for i in range(2)]
        self.assertTrue(labels[0].startswith('01'))
        self.assertTrue(labels[1].startswith('02'))

    def test_delete_work_without_selection_gives_feedback(self):
        studio = self.window.studio
        studio.work_combo.setCurrentIndex(0)
        studio.delete_work()
        self.assertEqual(studio.operation.text(), '请先选择要删除的作品')

    def test_saved_eq_delete_available_offline(self):
        import presets
        from unittest.mock import patch
        with patch.object(presets, 'load',
                          return_value=[{'name': '夜间', 'gains': [0] * 7}]):
            self.window.is_connected = False
            self.window.eq_loaded = False
            self.window.load_saved_presets()
            self.window.set_enabled(False)
        self.assertTrue(self.window.saved_combo.isEnabled())
        self.assertTrue(self.window.saved_delete.isEnabled())
        self.assertFalse(self.window.saved_apply.isEnabled())

    def test_eq_zero_button_only_zeroes_until_apply(self):
        actions = []

        class Worker:
            def send(self, action, value=None, future=None):
                actions.append((action, value))

            def isRunning(self):
                return False

        self.window.worker = Worker()
        self.window.is_connected = True
        self.window.eq_loaded = True
        self.window.eq_original_gains=[1.0]*7
        for slider in self.window.eq_sliders: slider.setValue(2)
        self.window.set_enabled(True)
        self.window.eq_reset.click()
        # Gemini round: reset only zeroes the sliders; the single
        # 应用均衡器 commit writes to the speaker.
        self.assertEqual(actions, [])
        self.assertEqual(self.window.eq_reset.text(), '重置为 0 dB')
        self.assertTrue(self.window.eq_apply.isEnabled())
        self.window.eq_apply.click()
        self.assertEqual(actions[-1], ('equalizer', [0.0] * 7))


if __name__ == '__main__':
    unittest.main()
