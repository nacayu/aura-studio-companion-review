"""Regression tests for the Gemini Neon High frontend review round."""
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from design import STYLE, EqSlider
from transport import Lighting


class FakeVolumeController:
    def __init__(self):
        from volume import VolumeState
        self.state = VolumeState('Aura Studio 5', 42, False)

    def read(self):
        return self.state

    def set_percent(self, percent):
        from volume import VolumeState
        self.state = VolumeState(self.state.device_name, percent, False)
        return self.state

    def set_muted(self, muted):
        from volume import VolumeState
        self.state = VolumeState(self.state.device_name, self.state.percent, muted)
        return self.state


class EqSliderGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_fill_is_anchored_at_zero_db(self):
        slider = EqSlider('#80a9f1')
        slider.resize(44, 135)
        slider.setValue(0)
        top, bottom = slider.fill_span()
        self.assertAlmostEqual(top, bottom, places=5)
        self.assertAlmostEqual(top, slider.zero_y(), places=5)

    def test_gain_fills_upward_and_cut_downward(self):
        slider = EqSlider('#80a9f1')
        slider.resize(44, 135)
        slider.setValue(6)  # +3 dB
        top, bottom = slider.fill_span()
        self.assertLess(top, slider.zero_y())
        self.assertAlmostEqual(bottom, slider.zero_y(), places=5)
        slider.setValue(-6)  # -3 dB
        top, bottom = slider.fill_span()
        self.assertAlmostEqual(top, slider.zero_y(), places=5)
        self.assertGreater(bottom, slider.zero_y())

    def test_slider_handle_has_visible_border_states(self):
        self.assertIn('QSlider::handle:horizontal:hover', STYLE)
        self.assertIn('QSlider::handle:horizontal:pressed', STYLE)
        self.assertIn('border:2px solid #aeb6c2', STYLE)


class FrontendStateTests(unittest.TestCase):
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
        self.window = main.MainWindow(settings=settings,
                                      volume_controller=FakeVolumeController())
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.close()
        self.app.processEvents()
        self.temp.cleanup()

    def _connect_with_light(self, enabled=True, pattern=17, colors=None):
        self.window.is_connected = True
        light = Lighting(enabled, 64, pattern, 2, 1,
                         {16: 60, 17: 64, 21: 50},
                         colors if colors is not None else {17: (0xc0, 70, 111, 168)})
        self.window.on_event('light', light)
        self.app.processEvents()
        return light

    def _load_eq(self, gains):
        bands = [(125 * (2 ** i), gain, 1, 1.0) for i, gain in enumerate(gains)]
        self.window.is_connected = True
        self.window.on_event('equalizer', bands)
        self.app.processEvents()

    def test_light_off_greys_dead_controls_and_toggle_shows_state(self):
        self._connect_with_light(enabled=False)
        self.assertIn('已关闭', self.window.light_button.text())
        self.assertFalse(self.window.light_button.isChecked())
        self.assertFalse(self.window.slider.isEnabled())
        self.assertFalse(any(b.isEnabled() for b in self.window.patterns.values()))
        self.assertFalse(self.window.color_button.isEnabled())
        self._connect_with_light(enabled=True)
        self.assertIn('已开启', self.window.light_button.text())
        self.assertTrue(self.window.light_button.isChecked())
        self.assertTrue(self.window.slider.isEnabled())

    def test_colour_support_is_per_pattern_not_hardcoded(self):
        self._connect_with_light(pattern=17, colors={17: (0xc0, 70, 111, 168)})
        self.assertTrue(self.window.color_button.isEnabled())
        self.assertIn('#466fa8', self.window.color_button.text())
        self.assertIn('支持自定义颜色', self.window.color_hint.text())
        # A pattern whose colour entry is not a custom colour disables
        # the row with an explanation instead of silently doing nothing.
        self._connect_with_light(pattern=16, colors={16: (0x01, 2)})
        self.assertFalse(self.window.color_button.isEnabled())
        self.assertIn('不支持自定义颜色', self.window.color_hint.text())

    def test_eq_dirty_state_and_apply_button(self):
        self._load_eq([0.0] * 7)
        self.assertFalse(self.window.eq_apply.isEnabled())
        self.assertEqual(self.window.eq_apply.text(), '已应用')
        self.window.eq_sliders[0].setValue(2)
        self.app.processEvents()
        self.assertTrue(self.window.eq_apply.isEnabled())
        self.assertEqual(self.window.eq_apply.text(), '应用均衡器')
        self.assertIn('未应用', self.window.eq_state.text())

    def test_eq_preset_highlight_and_manual_edit_clears_it(self):
        import presets
        gains = list(presets.RECOMMENDED['流行'])
        self._load_eq(gains)
        checked = [b.text() for b in self.window.recommended_buttons if b.isChecked()]
        self.assertEqual(checked, ['流行'])
        self.assertIn('流行', self.window.eq_state.text())
        self.window.eq_sliders[0].setValue(self.window.eq_sliders[0].value() + 1)
        self.app.processEvents()
        self.assertFalse(any(b.isChecked() for b in self.window.recommended_buttons))
        self.assertIn('自定义（未应用）', self.window.eq_state.text())

    def test_volume_row_scope_note_and_mute_state(self):
        import time
        deadline = time.monotonic() + 4
        while self.window.volume_task is not None and time.monotonic() < deadline:
            self.app.processEvents(); time.sleep(0.01)
        self.assertIn('仅控制 Windows 电脑音量', self.window.volume_status.text())
        self.assertIn('不影响手机蓝牙', self.window.volume_status.text())
        self.assertEqual(self.window.volume_value.text(), '42%')

    def test_standby_is_single_segmented_row_without_duplicate_text(self):
        positions = [b.property('position') for b in self.window.standby_buttons.values()]
        self.assertEqual(positions[0], 'first')
        self.assertEqual(positions[-1], 'last')
        self.window.on_event('standby', (3600, 3600))
        self.assertEqual(self.window.device_standby_value.text(), '1 小时')
        self.assertTrue(self.window.standby_buttons[3600].isChecked())

    def test_workshop_empty_state_disables_actions(self):
        studio = self.window.studio
        studio.set_connected(True)
        studio.refresh_workshop_state()
        self.assertIn('0 步', studio.steps_title.text())
        # The workshop tab is not the visible tab, so check the widget's
        # own hidden flag rather than effective visibility.
        self.assertFalse(studio.steps_empty.isHidden())
        for widget in (studio.remove_step_button, studio.clear_steps_button,
                       studio.save_work_button, studio.export_draft_button,
                       studio.play_draft_button):
            self.assertFalse(widget.isEnabled(), widget.text())
        studio.add_step()
        self.app.processEvents()
        self.assertIn('1 步', studio.steps_title.text())
        self.assertTrue(studio.steps_empty.isHidden())
        self.assertTrue(studio.play_draft_button.isEnabled())
        self.assertTrue(studio.remove_step_button.isEnabled())
        # Saving still needs a name.
        self.assertFalse(studio.save_work_button.isEnabled())
        studio.work_name.setText('雨夜')
        self.app.processEvents()
        self.assertTrue(studio.save_work_button.isEnabled())
        self.assertTrue(studio.export_draft_button.isEnabled())

    def test_workshop_has_no_developer_jargon(self):
        studio = self.window.studio
        self.assertNotIn('Codex', studio.suggest_info.text())
        self.assertNotIn('MCP', studio.suggest_info.text())

    def test_song_memory_buttons_follow_track_and_count(self):
        studio = self.window.studio
        studio.running = False
        studio.media_data = None
        studio.refresh_memory_state()
        self.assertFalse(studio.remember_button.isEnabled())
        studio.running = True
        studio.media_data = {'title': '歌', 'artist': '人'}
        studio.refresh_memory_state()
        self.assertTrue(studio.remember_button.isEnabled())
        self.assertIn('已记忆', studio.memory_count.text())

    def test_segmented_buttons_do_not_jump(self):
        self.window.navigate(0)
        self._connect_with_light(enabled=True)
        buttons = (list(self.window.speed_buttons.values())
                   + list(self.window.area_buttons.values())
                   + list(self.window.standby_buttons.values()))
        before = [(b.width(), b.height()) for b in buttons]
        for button in buttons:
            button.setChecked(True)
            button.setFocus()
            self.app.processEvents()
            button.setChecked(False)
        after = [(b.width(), b.height()) for b in buttons]
        self.assertEqual(before, after)


if __name__ == '__main__':
    unittest.main()
