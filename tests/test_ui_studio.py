import concurrent.futures
from datetime import datetime
import os
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QSettings, QTime
from PySide6.QtWidgets import QApplication, QTabWidget
import bridge
import main

class FakeWorker:
    def __init__(self): self.actions=[]
    def send(self,action,value=None,future=None):
        self.actions.append((action,value))
        if future: future.set_result({'confirmed':True,'action':action})
    def isRunning(self): return False

class FakeMonitor:
    def __init__(self,*args): self.started=False
    def start(self): self.started=True
    def stop(self): self.started=False

class StudioUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.env=patch.dict(os.environ,{'LOCALAPPDATA':self.temp.name}); self.env.start()
        QSettings.setDefaultFormat(QSettings.IniFormat); QSettings.setPath(QSettings.IniFormat,QSettings.UserScope,self.temp.name)
        settings=QSettings(os.path.join(self.temp.name,'settings.ini'),QSettings.IniFormat)
        self.window=main.MainWindow(settings=settings); self.window.worker=FakeWorker(); self.window.is_connected=True; self.window.studio.set_connected(True)
        self.assertTrue(os.path.normcase(os.path.normpath(self.window.studio.settings.fileName())).startswith(os.path.normcase(os.path.normpath(self.temp.name))))
    def tearDown(self):
        self.window.close(); self.app.processEvents(); self.env.stop(); self.temp.cleanup()
    def call_bridge(self,action,payload=None):
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(bridge.call,action,payload)
            deadline=time.monotonic()+4
            while not future.done() and time.monotonic()<deadline:
                self.app.processEvents(); time.sleep(.01)
            return future.result(timeout=1)
    def test_app_bridge_and_remote_work_reuse_worker(self):
        result=self.call_bridge('scene',{'brightness':43})
        self.assertTrue(result['confirmed']); self.assertEqual(self.window.worker.actions[-1],('scene',{'brightness':43}))
        work={'name':'测试','steps':[{'seconds':4,'scene':{'brightness':34}}]}
        result=self.call_bridge('play_work',work)
        self.assertTrue(result['started']); self.assertEqual(self.window.worker.actions[-1],('scene',{'brightness':34}))
    def test_music_is_opt_in_and_manual_stop_ends_capture(self):
        with patch('studio.music.AudioMonitor',FakeMonitor),patch('studio.music.MediaMonitor',FakeMonitor):
            studio=self.window.studio
            self.assertFalse(studio.running); self.assertIsNone(studio.audio)
            studio.start_music(); monitor=studio.audio
            self.assertTrue(studio.running); self.assertTrue(monitor.started)
            studio.on_audio({'level':.8,'bass':.5,'high':.2}); studio.tick()
            self.assertEqual(self.window.worker.actions[-1][0],'scene')
            self.window.send('brightness',50)
            self.assertFalse(studio.running); self.assertFalse(monitor.started)
    def test_daily_schedule_dispatches_once_per_day(self):
        studio=self.window.studio
        work={'name':'定时测试','steps':[{'seconds':3,'scene':{'brightness':35}}]}
        studio.work_combo.addItem(work['name'],work); studio.work_combo.setCurrentIndex(1)
        studio.time.setTime(QTime(21,0)); studio.schedule.setChecked(True)
        with patch('studio.datetime') as clock:
            clock.now.return_value=datetime(2026,12,1,21,0,3)
            studio.tick(); self.assertEqual(self.window.worker.actions[-1],('scene',{'brightness':35}))
            count=len(self.window.worker.actions); studio.tick(); self.assertEqual(len(self.window.worker.actions),count)
    def test_page_navigation_and_compact_layout(self):
        self.window.resize(780,650); self.window.show(); self.app.processEvents()
        for index,title in enumerate(('灯光与氛围','声音与均衡器','设备与设置','AI 氛围工作室')):
            self.window.navigate(index); self.app.processEvents()
            self.assertEqual(self.window.page_title.text(),title)
            self.assertTrue(self.window.nav[index].isChecked())
        tabs=self.window.studio.findChild(QTabWidget)
        self.assertEqual(tabs.count(),4)
        for index in range(4): tabs.setCurrentIndex(index); self.app.processEvents(); self.assertEqual(tabs.currentIndex(),index)
    def test_status_preview_and_connection_guidance(self):
        studio=self.window.studio
        # Connection state lives in the sidebar card; the music page
        # must not repeat it a third time.
        self.assertNotIn('已连接',studio.music_status.text())
        self.assertIn('选择声音来源',studio.music_status.text())
        studio.agent_state.setCurrentIndex(2); studio.agent_preview.click()
        action,scene=self.window.worker.actions[-1]
        self.assertEqual(action,'scene'); self.assertEqual(scene['mode'],'fireplace')
        studio.set_connected(False)
        self.assertFalse(studio.music_button.isEnabled()); self.assertIn('连接音响',studio.music_status.text())

if __name__=='__main__': unittest.main()
