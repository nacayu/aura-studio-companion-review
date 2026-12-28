"""Aura Studio 5 Windows companion. Real device state is the source of truth."""
import asyncio
import concurrent.futures
import json
import sys
from PySide6.QtCore import Qt, QThread, Signal, QRectF, QSize
from PySide6.QtGui import QColor, QPainter, QPen, QLinearGradient, QRadialGradient, QPainterPath, QFont
from PySide6.QtWidgets import (QApplication, QWidget, QMainWindow, QHBoxLayout,
    QVBoxLayout, QGridLayout, QFrame, QLabel, QPushButton, QSlider,
    QStackedWidget, QSizePolicy, QScrollArea, QBoxLayout, QColorDialog,
    QComboBox, QInputDialog, QMessageBox)
from transport import AuraSession
from art import SpeakerArt, PALETTES
import presets
import bridge
import snapshot as snapshot_module
from volume import ComputerVolume, VolumeUnavailable
from control import apply_scene
from dataclasses import asdict
from studio import Studio
import scenes

PATTERNS = {16:'海洋', 17:'极光', 18:'繁花', 19:'日出', 20:'壁炉', 21:'纯色'}
AREAS = {1:'全部灯光', 2:'仅核心', 3:'仅投影'}
SPEEDS = {1:'舒缓', 2:'均衡', 3:'活跃'}
STANDBY = {0:'从不', 600:'10 分钟', 3600:'1 小时', 7200:'2 小时', 14400:'4 小时'}

from design import STYLE, navigation_icon, color_icon, ComboBox as QComboBox, AdaptiveStack, reverse_pair, EqSlider


class Worker(QThread):
    event = Signal(str, object)
    def __init__(self):
        super().__init__()
        self.loop = None
        self.actions = None
        self.task = None
        self.session_ready = False
        self.snapshot = None
        self._cancelled = False

    def run(self):
        try:
            asyncio.run(self.main())
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            self.event.emit('error', str(exc) or type(exc).__name__)
        finally:
            self.loop = self.actions = self.task = None
            self.event.emit('disconnected', None)

    def send(self, action, value=None, future=None):
        if self.loop and self.actions:
            self.loop.call_soon_threadsafe(self.actions.put_nowait, (action, value, future))

    def shutdown(self):
        self._cancelled = True
        if self.loop and self.task:
            if self.session_ready and self.actions:
                self.loop.call_soon_threadsafe(self.actions.put_nowait, ('stop', None, None))
            else:
                self.loop.call_soon_threadsafe(self.task.cancel)

    async def main(self):
        self.loop = asyncio.get_running_loop()
        self.task = asyncio.current_task()
        self.actions = asyncio.Queue()
        session = AuraSession(lambda k, v: self.event.emit(k, v))
        try:
            if self._cancelled:
                return
            await session.connect()
            self.session_ready = True
            self.event.emit('connected', None)
            equalizer_bands = ()
            standby_seconds = None
            try:
                equalizer_bands = await session.read_equalizer()
            except Exception:
                pass
            try:
                standby_seconds = (await session.read_standby())[0]
            except Exception:
                pass
            # Snapshot exactly what was read at connection time so the
            # user can undo later tweaks.  This is not a factory reset.
            self.snapshot = snapshot_module.capture(
                session.light, equalizer_bands, standby_seconds)
            self.event.emit('snapshot', True)
            while session.client.is_connected:
                try:
                    action, value, future = await asyncio.wait_for(self.actions.get(), 4)
                except asyncio.TimeoutError:
                    try:
                        await session.refresh()
                    except Exception:
                        self.event.emit('error', '音响状态同步中断，请重新连接。')
                        return
                    continue
                if action == 'stop':
                    return
                if future and future.cancelled():
                    continue
                self.event.emit('busy', True)
                result = None
                try:
                    if action == 'switch': await session.set_switch(value)
                    elif action == 'brightness': await session.set_brightness(value)
                    elif action == 'pattern': await session.set_pattern(value)
                    elif action == 'dynamics': await session.set_dynamics(value)
                    elif action == 'element': await session.set_element(value)
                    elif action == 'color': await session.set_color(*value)
                    elif action == 'equalizer':
                        bands=await session.set_equalizer(value)
                        result={'confirmed':True,'bands':[{'frequency_hz':b[0],'gain_db':b[1]} for b in bands]}
                    elif action == 'standby':
                        setting,_=await session.set_standby(value)
                        result={'confirmed':True,'auto_standby_seconds':setting}
                    elif action == 'restore_snapshot':
                        if self.snapshot is None:
                            raise RuntimeError('还没有连接时的状态快照')
                        result=await snapshot_module.restore(session,self.snapshot)
                        for reader in (session.read_equalizer, session.read_standby):
                            try: await reader()
                            except Exception: pass
                    elif action == 'scene':
                        result=await apply_scene(session,value)
                        self.event.emit('scene_result',result)
                    elif action == 'remote_status':
                        warnings=[]; bands=[]; standby=None
                        try: bands=await session.read_equalizer()
                        except Exception as exc: warnings.append('均衡器读取失败：'+str(exc))
                        try: standby=(await session.read_standby())[0]
                        except Exception as exc: warnings.append('自动待机读取失败：'+str(exc))
                        result={'model':'Aura Studio 5','lighting':asdict(session.light),
                                'equalizer':[{'frequency_hz':b[0],'gain_db':b[1]} for b in bands],
                                'equalizer_category':session.equalizer_payload[0] if session.equalizer_payload else None,
                                'auto_standby_seconds':standby,'warnings':warnings}
                    elif action == 'refresh':
                        await session.refresh()
                        for reader in (session.read_equalizer, session.read_standby):
                            try: await reader()
                            except Exception: pass
                    else:
                        raise ValueError('不支持的操作')
                    if future and not future.done(): future.set_result(result if action in ('scene','remote_status','equalizer','standby','restore_snapshot') else {'confirmed':True})
                    self.event.emit('status', '已同步音响状态')
                except Exception as exc:
                    if future and not future.done(): future.set_exception(exc)
                    self.event.emit('error', '操作未确认：' + (str(exc) or type(exc).__name__))
                    try:
                        await session.refresh()
                        if action in ('equalizer','restore_snapshot'): await session.read_equalizer()
                        if action in ('standby','restore_snapshot'): await session.read_standby()
                    except Exception:
                        self.event.emit('stale', None)
                finally:
                    self.event.emit('busy', False)
        finally:
            self.session_ready = False
            # Never leave a bridge caller waiting on a future that the
            # exiting loop will not process.
            if self.actions:
                while not self.actions.empty():
                    try:
                        _action, _value, pending = self.actions.get_nowait()
                    except Exception:
                        break
                    if pending and not pending.done():
                        pending.set_exception(RuntimeError('音响已断开'))
            await session.close()


class VolumeTask(QThread):
    """Run one Windows endpoint-volume operation off the UI thread."""
    done = Signal(object, object)
    def __init__(self, controller, operation, value=None):
        super().__init__()
        self.controller = controller
        self.operation = operation
        self.value = value
    def run(self):
        try:
            if self.operation == 'read':
                state = self.controller.read()
            elif self.operation == 'percent':
                state = self.controller.set_percent(self.value)
            else:
                state = self.controller.set_muted(self.value)
            self.done.emit(state, None)
        except Exception as exc:
            self.done.emit(None, exc)


def label(text, name=None):
    result = QLabel(text)
    if name: result.setObjectName(name)
    result.setWordWrap(True)
    return result


def card():
    c=QFrame(); c.setObjectName('card'); return c


class MainWindow(QMainWindow):
    stop_automatic = Signal()
    play_remote_work = Signal(object, object)
    studio_remote = Signal(str, object)
    def __init__(self,settings=None,volume_controller=None):
        super().__init__(); self.worker=None; self.current=None; self.is_connected=False; self.eq_loaded=False; self.eq_original_gains=[]; self.eq_dirty=set()
        self.volume_controller=volume_controller or ComputerVolume(); self.volume_task=None; self.volume_available=False; self.has_snapshot=False; self._busy=False
        self._volume_pending=None; self._volume_last=None; self._stopping=False
        self.setWindowTitle('AURA · 琉璃 5 控制'); self.resize(1240,800); self.setMinimumSize(760,560)
        root=QWidget(); root.setObjectName('main'); self.setCentralWidget(root)
        outer=QHBoxLayout(root); outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)
        side=QWidget(); side.setObjectName('sidebar'); side.setFixedWidth(205); sl=QVBoxLayout(side); sl.setContentsMargins(16,27,16,18); sl.setSpacing(4)
        sl.addWidget(label('AURA', 'brand')); sl.addWidget(label('STUDIO COMPANION', 'brandSub')); sl.addSpacing(36)
        sl.addWidget(label('  我的空间', 'sideLabel')); sl.addSpacing(7)
        self.stack=AdaptiveStack(); self.nav=[]
        for idx, name in enumerate(['灯光与氛围','声音与均衡器','设备与设置','AI 氛围工作室']):
            b=QPushButton(name); b.setObjectName('nav'); b.setIcon(navigation_icon(idx)); b.setIconSize(QSize(19,19)); b.setCheckable(True); b.setFixedHeight(42); b.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed); b.clicked.connect(lambda checked=False, i=idx:self.navigate(i)); sl.addWidget(b); self.nav.append(b)
        sl.addStretch(); device_tile=QFrame(); device_tile.setObjectName('sidebarCard'); dt=QVBoxLayout(device_tile); dt.setContentsMargins(14,13,14,13); dt.setSpacing(6); dt.addWidget(label('AURA STUDIO 5','sidebarDevice')); self.side_status=label('●  等待连接','small'); dt.addWidget(self.side_status)
        self.connect_button=QPushButton('连接音响'); self.connect_button.setObjectName('primary'); self.connect_button.setFixedHeight(38); self.connect_button.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed); self.connect_button.clicked.connect(self.toggle_connection); dt.addWidget(self.connect_button); sl.addWidget(device_tile); outer.addWidget(side)
        content=QWidget(); layout=QVBoxLayout(content); layout.setContentsMargins(38,29,38,26); layout.setSpacing(12)
        self.page_title=label('灯光与氛围','title'); layout.addWidget(self.page_title)
        self.connection=label('等待连接 · 首次使用请先在 Windows 蓝牙设置中配对音响','subtitle'); layout.addWidget(self.connection)
        self.stack.addWidget(self._scroll(self.lighting_page())); self.stack.addWidget(self._scroll(self.sound_page())); self.stack.addWidget(self._scroll(self.device_page()))
        self.studio=Studio(settings=settings); self.studio.apply.connect(lambda scene:self.send('scene',scene)); self.stop_automatic.connect(self.studio.stop_all); self.play_remote_work.connect(self.start_remote_work); self.studio_remote.connect(self.handle_studio_remote); self.stack.addWidget(self.studio)
        layout.addWidget(self.stack,1); outer.addWidget(content,1)
        self.navigate(0); self.set_enabled(False)
        self.load_saved_presets()
        self.bridge=bridge.Bridge(self.bridge_dispatch)
        self.refresh_volume()

    def bridge_dispatch(self, request):
        if not isinstance(request,dict): raise ValueError('无效请求')
        action=request.get('action'); payload=request.get('payload')
        if action in ('studio_state','music_start','screen_start','automatic_stop'):
            future=concurrent.futures.Future(); self.studio_remote.emit(action,future)
            try: return future.result(timeout=5)
            except concurrent.futures.TimeoutError as exc: future.cancel(); raise RuntimeError('桌面应用无响应') from exc
        if action not in ('remote_status','scene','equalizer','standby','play_work'): raise ValueError('不支持的操作')
        # Validate first: a malformed request must not stop automatic
        # mode or be reported as a connection problem.
        if action=='scene': payload=scenes.validate(payload)
        elif action=='equalizer':
            if not isinstance(payload,(list,tuple)) or len(payload)!=7 or any(
                    isinstance(v,bool) or not isinstance(v,(int,float))
                    or not -6 <= v <= 6 for v in payload):
                raise ValueError('均衡器需要七个 -6 至 +6 dB 的增益')
            payload=list(payload)
        elif action=='standby':
            if type(payload) is not int or payload not in STANDBY:
                raise ValueError('音响不支持此待机时间')
        elif action=='play_work':
            payload=scenes.validate_work(payload)
        if not self.worker or not self.is_connected: raise RuntimeError('请先在桌面应用连接音响')
        if action=='play_work':
            work=payload; future=concurrent.futures.Future(); self.play_remote_work.emit(work,future)
            try: return future.result(timeout=5)
            except concurrent.futures.TimeoutError as exc: future.cancel(); raise RuntimeError('桌面应用无响应') from exc
        if action != 'remote_status': self.stop_automatic.emit()
        future=concurrent.futures.Future(); self.worker.send(action,payload,future)
        try: return future.result(timeout=40)
        except concurrent.futures.TimeoutError as exc:
            future.cancel(); raise RuntimeError('音响响应超时，操作可能已部分执行；请刷新设备状态') from exc

    def start_remote_work(self,work,future):
        if future.done(): return
        if not self.is_connected: future.set_exception(RuntimeError('音响已断开')); return
        self.studio.reload_works(); self.studio.play(work['steps'])
        future.set_result({'started':True,'name':work['name'],'note':'已提交异步播放；各步骤仍需音响确认'})

    def handle_studio_remote(self,action,future):
        if future.done(): return
        if action in ('music_start','screen_start') and not self.is_connected:
            future.set_exception(RuntimeError('请先在桌面应用连接音响')); return
        if action=='music_start': self.studio.start_music()
        elif action=='screen_start' and not self.studio.screen_running: self.studio.toggle_screen()
        elif action=='automatic_stop': self.studio.stop_all()
        future.set_result({'connected':self.is_connected,'music_running':self.studio.running,
                           'screen_running':self.studio.screen_running,'music':self.studio.media_data if self.studio.running else None,
                           'audio_source':self.studio.source.currentText(),
                           'music_status':self.studio.music_status.text(),'screen_status':self.studio.screen_status.text(),
                           'note':'采集启动后仍可能异步失败，请再次读取状态'})

    @staticmethod
    def _scroll(widget):
        scroll=QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setStyleSheet('QScrollArea {background:transparent; border:0;}')
        scroll.viewport().setAutoFillBackground(False)
        scroll.setWidget(widget)
        return scroll

    def navigate(self, idx):
        self.stack.setCurrentIndex(idx)
        self.stack.updateGeometry()
        self.page_title.setText(('灯光与氛围','声音与均衡器','设备与设置','AI 氛围工作室')[idx])
        for i,b in enumerate(self.nav): b.setChecked(i==idx)
        self.adjust_layout()
        if idx==1 and hasattr(self,'volume_slider'): self.refresh_volume()

    def lighting_page(self):
        page=QWidget(); row=QBoxLayout(QBoxLayout.LeftToRight, page); self.page_row=row; self.lighting_compact=False; row.setContentsMargins(0,5,0,0); row.setSpacing(16)
        hero=QFrame(); self.hero=hero; hero.setObjectName('hero'); hl=QVBoxLayout(hero); hl.setContentsMargins(25,24,25,22)
        hl.addWidget(label('灯光预览','sectionTitle')); self.art=SpeakerArt(); hl.addWidget(self.art,1)
        self.hero_text=label('连接音响后，即可读取当前氛围','muted'); hl.addWidget(self.hero_text); hl.addWidget(label('拖动旋转模型 · 光影根据设置模拟','small')); row.addWidget(hero, 4)
        right=QVBoxLayout(); right.setSpacing(14)
        controls=card(); cl=QVBoxLayout(controls); cl.setContentsMargins(22,19,22,19); cl.setSpacing(10)
        top=QHBoxLayout(); top.addWidget(label('灯光控制','sectionTitle')); top.addStretch(); self.light_button=QPushButton('○  灯光已关闭'); self.light_button.setObjectName('lightToggle'); self.light_button.setCheckable(True); self.light_button.setFixedSize(132,40); self.light_button.clicked.connect(lambda:self.send('switch',not self.current.enabled)); top.addWidget(self.light_button); cl.addLayout(top)
        r=QHBoxLayout(); r.addWidget(label('亮度','muted')); r.addStretch(); self.brightness_value=label('--','value'); r.addWidget(self.brightness_value); cl.addLayout(r)
        self.slider=QSlider(Qt.Horizontal); self.slider.setRange(0,100); self.slider.valueChanged.connect(lambda v:self.brightness_value.setText(f'{v}%')); self.slider.sliderReleased.connect(lambda:self.send('brightness',self.slider.value())); cl.addWidget(self.slider)
        cl.addWidget(label('光影模式','muted')); grid=QGridLayout(); grid.setSpacing(7); self.patterns={}
        for n,(ident,name) in enumerate(PATTERNS.items()):
            b=QPushButton(name); b.setObjectName('pattern'); b.setCheckable(True)
            b.setIcon(color_icon(PALETTES[ident][0])); b.setIconSize(QSize(17,17))
            b.setFixedHeight(44); b.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
            b.clicked.connect(lambda checked=False, i=ident:self.send('pattern',i)); self.patterns[ident]=b; grid.addWidget(b,n//3,n%3)
        cl.addLayout(grid)
        color_row=QHBoxLayout(); color_row.setSpacing(10); color_row.addWidget(label('灯光颜色','muted')); self.color_button=QPushButton('选择颜色'); self.color_button.setObjectName('outline'); self.color_button.setFixedSize(150,40); self.color_button.clicked.connect(self.choose_color); color_row.addWidget(self.color_button); self.color_hint=label('连接后确认当前模式是否支持','small'); color_row.addWidget(self.color_hint,1); cl.addLayout(color_row); controls.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Maximum); right.addWidget(controls)
        detail=card(); dl=QVBoxLayout(detail); dl.setContentsMargins(22,18,22,18); dl.setSpacing(9)
        dl.addWidget(label('光影细节','sectionTitle')); dl.addWidget(label('动态强度','muted')); self.speed_buttons=self.button_row(dl,SPEEDS,'dynamics')
        dl.addWidget(label('灯光区域','muted')); self.area_buttons=self.button_row(dl,AREAS,'element'); dl.addStretch(); detail.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding); right.addWidget(detail,1); row.addLayout(right,6); return page

    def button_row(self, layout, options, action):
        # Compact segmented selector: joined segments, one checked at a time.
        row=QHBoxLayout(); row.setSpacing(0); buttons={}
        tips={2:'只亮音响核心灯光',3:'只亮投影灯光',1:'核心和投影都亮'}
        items=list(options.items())
        for n,(ident,name) in enumerate(items):
            b=QPushButton(name); b.setObjectName('segment'); b.setCheckable(True)
            b.setProperty('position','first' if n==0 else 'last' if n==len(items)-1 else 'middle')
            if action=='element' and ident in tips: b.setToolTip(tips[ident])
            b.setFixedHeight(38); b.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
            b.clicked.connect(lambda checked=False,i=ident:self.send(action,i)); row.addWidget(b,1); buttons[ident]=b
        layout.addLayout(row); return buttons

    def sound_page(self):
        page=QWidget(); layout=QVBoxLayout(page); layout.setContentsMargins(0,8,0,0); layout.setSpacing(14)
        # --- Computer output volume (Windows side, not the speaker) ---
        vc=card(); vl=QVBoxLayout(vc); vl.setContentsMargins(28,18,28,18); vl.setSpacing(8)
        vl.addWidget(label('电脑输出音量','sectionTitle'))
        volume_row=QHBoxLayout(); volume_row.setSpacing(12)
        volume_row.addWidget(label('电脑音量','muted'))
        self.volume_slider=QSlider(Qt.Horizontal); self.volume_slider.setMinimumWidth(70); self.volume_slider.setRange(0,100); self.volume_slider.setEnabled(False)
        self.volume_slider.valueChanged.connect(lambda v:self.volume_value.setText(f'{v}%'))
        self.volume_slider.sliderReleased.connect(lambda:self.set_volume_percent(self.volume_slider.value()))
        volume_row.addWidget(self.volume_slider,1)
        self.volume_value=label('--','value'); self.volume_value.setFixedWidth(52); self.volume_value.setAlignment(Qt.AlignRight|Qt.AlignVCenter); volume_row.addWidget(self.volume_value)
        self.volume_mute=QPushButton('静音'); self.volume_mute.setObjectName('outline'); self.volume_mute.setCheckable(True); self.volume_mute.setFixedSize(88,40); self.volume_mute.setEnabled(False)
        self.volume_mute.clicked.connect(lambda checked=False:self.set_volume_muted(checked)); volume_row.addWidget(self.volume_mute)
        vl.addLayout(volume_row)
        self.volume_status=label('正在读取电脑音量…','scopeNote'); vl.addWidget(self.volume_status)
        vc.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Maximum); layout.addWidget(vc)
        # --- Speaker 7-band EQ (device side) ---
        c=card(); l=QVBoxLayout(c); l.setContentsMargins(28,18,28,18); l.setSpacing(10)
        head=QHBoxLayout(); head.addWidget(label('7 段均衡器','sectionTitle')); head.addStretch()
        self.eq_state=label('连接音响后读取','small'); head.addWidget(self.eq_state); l.addLayout(head)
        l.addWidget(label('一键推荐 · 点选后直接应用到音响','muted'))
        suggestions=QHBoxLayout(); suggestions.setSpacing(7); self.recommended_buttons=[]; self.recommended_gains=[]
        for name,gains in presets.RECOMMENDED.items():
            b=QPushButton(name); b.setObjectName('preset'); b.setCheckable(True); b.setFixedHeight(38); b.setMinimumWidth(52); b.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
            b.clicked.connect(lambda checked=False,g=gains:self.apply_recommended(g)); suggestions.addWidget(b,1)
            self.recommended_buttons.append(b); self.recommended_gains.append(tuple(gains))
        l.addLayout(suggestions)
        self.eq_grid=QHBoxLayout(); self.eq_labels=[]; self.eq_sliders=[]
        eq_colors=('#4a86e8','#4a7de0','#5578d8','#636fd0','#7165c8','#7f5cbf','#8d53b5')
        scale=QVBoxLayout(); scale.setSpacing(0)
        scale.addWidget(label('','eqValue'))
        for caption in ('+6 dB','0','-6 dB'):
            scale.addWidget(label(caption,'small'),alignment=Qt.AlignRight)
            if caption!='-6 dB': scale.addStretch()
        scale.addWidget(label('','muted'))
        self.eq_grid.addLayout(scale)
        for index,hue in enumerate(eq_colors):
            col=QVBoxLayout(); hz=label('—','muted'); val=label('—','eqValue')
            slider=EqSlider(hue); slider.setTickInterval(1); slider.setMinimumHeight(105); slider.setMaximumHeight(135); slider.setValue(0); slider.setFixedWidth(38)
            slider.valueChanged.connect(lambda v, target=val, i=index:self.eq_changed(i,v,target))
            col.addWidget(val,alignment=Qt.AlignHCenter); col.addWidget(slider,1,alignment=Qt.AlignHCenter); col.addWidget(hz,alignment=Qt.AlignHCenter)
            self.eq_grid.addLayout(col,1); self.eq_labels.append((hz,val)); self.eq_sliders.append(slider)
        l.addLayout(self.eq_grid)
        actions=QHBoxLayout(); self.eq_reset=QPushButton('重置为 0 dB'); self.eq_reset.setObjectName('outline'); self.eq_reset.setFixedSize(132,42); self.eq_reset.clicked.connect(self.reset_eq); actions.addWidget(self.eq_reset)
        hint=label('归零后需点应用才写入','small'); hint.setWordWrap(False); actions.addWidget(hint); actions.addStretch()
        self.eq_apply=QPushButton('应用均衡器'); self.eq_apply.setObjectName('primary'); self.eq_apply.setFixedSize(132,42); self.eq_apply.clicked.connect(self.apply_eq); actions.addWidget(self.eq_apply); l.addLayout(actions)
        l.addWidget(label('个人配置（保存在本机）','muted'))
        saved=QHBoxLayout(); saved.setSpacing(8); self.saved_combo=QComboBox(); self.saved_combo.setMinimumWidth(70); self.saved_combo.addItem('选择已保存的配置',None); saved.addWidget(self.saved_combo,1)
        self.saved_apply=QPushButton('应用所选配置'); self.saved_apply.setObjectName('outline'); self.saved_apply.setFixedSize(124,40); self.saved_apply.clicked.connect(self.apply_saved); saved.addWidget(self.saved_apply)
        self.saved_save=QPushButton('保存当前'); self.saved_save.setObjectName('outline'); self.saved_save.setFixedSize(104,40); self.saved_save.clicked.connect(self.save_eq); saved.addWidget(self.saved_save)
        saved.addSpacing(18)
        self.saved_delete=QPushButton('删除'); self.saved_delete.setObjectName('dangerOutline'); self.saved_delete.setFixedSize(72,40); self.saved_delete.clicked.connect(self.delete_eq); saved.addWidget(self.saved_delete); l.addLayout(saved)
        c.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Maximum); layout.addWidget(c); layout.addStretch(); return page

    def device_page(self):
        page=QWidget(); layout=QVBoxLayout(page); layout.setContentsMargins(0,8,0,0); layout.setSpacing(14)
        info=card(); info.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Maximum); il=QVBoxLayout(info); il.setContentsMargins(25,18,25,18); il.setSpacing(10)
        il.addWidget(label('设备信息','sectionTitle'))
        grid=QGridLayout(); grid.setHorizontalSpacing(28); grid.setVerticalSpacing(8)
        self.device_status_value=label('等待连接','keyValue')
        self.device_standby_value=label('连接后读取','keyValue')
        self.device_light_value=label('连接后读取','keyValue')
        pairs=[('型号','Harman Kardon Aura Studio 5',None),('连接状态',None,self.device_status_value),
               ('自动待机',None,self.device_standby_value),('当前灯效',None,self.device_light_value)]
        for n,(key,value,widget) in enumerate(pairs):
            cell=QVBoxLayout(); cell.setSpacing(2); cell.addWidget(label(key,'key'))
            cell.addWidget(widget if widget is not None else label(value,'keyValue'))
            grid.addLayout(cell,n//2,n%2)
        il.addLayout(grid); layout.addWidget(info)
        c=card(); c.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Maximum); l=QVBoxLayout(c); l.setContentsMargins(25,18,25,18); l.setSpacing(10)
        l.addWidget(label('自动待机','sectionTitle'))
        l.addWidget(label('音响没有播放或操作时，按此时间进入待机。','small'))
        standby_row=QHBoxLayout(); standby_row.setSpacing(0); self.standby_buttons={}
        items=list(STANDBY.items())
        for n,(seconds,title) in enumerate(items):
            b=QPushButton(title); b.setObjectName('segment'); b.setCheckable(True)
            b.setProperty('position','first' if n==0 else 'last' if n==len(items)-1 else 'middle')
            b.setFixedHeight(40); b.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
            b.clicked.connect(lambda checked=False,s=seconds:self.send('standby',s)); standby_row.addWidget(b,1); self.standby_buttons[seconds]=b
        l.addLayout(standby_row); layout.addWidget(c)
        maintenance=card(); maintenance.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Maximum); ml=QVBoxLayout(maintenance); ml.setContentsMargins(25,18,25,18); ml.setSpacing(12)
        ml.addWidget(label('设备维护','sectionTitle'))
        row=QHBoxLayout(); desc=QVBoxLayout(); desc.setSpacing(2); desc.addWidget(label('刷新设备状态','keyValue')); desc.addWidget(label('重新从音响读取当前状态，不改变任何设置。固件更新和多音响连接仍需官方手机 App。','small')); row.addLayout(desc,1)
        self.refresh=QPushButton('刷新状态'); self.refresh.setObjectName('outline'); self.refresh.setFixedSize(118,42); self.refresh.clicked.connect(lambda:self.send('refresh',None)); row.addWidget(self.refresh); ml.addLayout(row)
        row=QHBoxLayout(); desc=QVBoxLayout(); desc.setSpacing(2); desc.addWidget(label('恢复连接时状态','keyValue')); desc.addWidget(label('撤销本次连接后的灯光、均衡器和待机改动，回到连接时读到的状态。不是恢复出厂。','small')); row.addLayout(desc,1)
        self.restore_button=QPushButton('恢复连接时状态'); self.restore_button.setObjectName('dangerOutline'); self.restore_button.setFixedSize(158,42); self.restore_button.setEnabled(False); self.restore_button.clicked.connect(self.restore_snapshot); row.addWidget(self.restore_button); ml.addLayout(row)
        layout.addWidget(maintenance); layout.addStretch(); return page

    def _run_volume(self, operation, value=None):
        if self.volume_task and self.volume_task.isRunning():
            # Keep the latest request instead of silently dropping it;
            # a dropped write would leave the slider lying about state.
            self._volume_pending=(operation,value)
            return
        self.volume_slider.setEnabled(False); self.volume_mute.setEnabled(False)
        task=VolumeTask(self.volume_controller,operation,value)
        self.volume_task=task
        task.done.connect(self._volume_done)
        task.finished.connect(self._volume_finished)
        task.start()

    def _volume_finished(self):
        self.volume_task=None
        pending, self._volume_pending = self._volume_pending, None
        if pending is not None:
            self._run_volume(*pending)

    def refresh_volume(self):
        if hasattr(self,'volume_slider'):
            self._run_volume('read')

    def set_volume_percent(self, percent):
        self._run_volume('percent',int(percent))

    def set_volume_muted(self, muted):
        self._run_volume('muted',bool(muted))

    def _volume_done(self, state, error):
        if error is not None or state is None:
            self.volume_available=False
            self.volume_slider.setEnabled(False); self.volume_mute.setEnabled(False)
            # Restore the last confirmed state so a failed write does
            # not leave the slider/mute button showing unapplied values.
            if self._volume_last is not None:
                self.volume_slider.blockSignals(True)
                self.volume_slider.setValue(self._volume_last.percent)
                self.volume_slider.blockSignals(False)
                self.volume_value.setText(f'{self._volume_last.percent}%')
                self.volume_mute.setChecked(self._volume_last.muted)
                self.volume_mute.setText('取消静音' if self._volume_last.muted else '静音')
            else:
                self.volume_value.setText('--')
                self.volume_mute.setChecked(False); self.volume_mute.setText('静音')
            message=str(error) if error else '电脑音量不可用'
            self.volume_status.setText(message)
            return
        self.volume_available=True
        self._volume_last=state
        self.volume_slider.blockSignals(True); self.volume_slider.setValue(state.percent); self.volume_slider.blockSignals(False)
        self.volume_value.setText(f'{state.percent}%')
        self.volume_mute.setChecked(state.muted)
        self.volume_mute.setText('取消静音' if state.muted else '静音')
        self.volume_slider.setEnabled(True); self.volume_mute.setEnabled(True)
        self.volume_status.setText(f'当前输出：{state.device_name} · 仅控制 Windows 电脑音量，不影响手机蓝牙播放')

    def restore_snapshot(self):
        if not self.is_connected or not self.has_snapshot:
            return
        answer=QMessageBox.question(
            self,'恢复连接时状态',
            '把灯光、均衡器和自动待机恢复到本次连接时读到的状态？')
        if answer != QMessageBox.Yes:
            return
        self.send('restore_snapshot',None)

    def toggle_connection(self):
        if self.worker and self.worker.isRunning():
            if not self.worker.session_ready or self._stopping:
                self.worker.shutdown(); self.connect_button.setEnabled(False)
                self.connection.setText('正在取消连接…'); return
            self._stopping=True
            self.worker.send('stop'); self.connection.setText('正在断开连接…'); return
        self._stopping=False
        self.connect_button.setText('取消连接')
        self.worker=Worker(); self.worker.event.connect(self.on_event); self.worker.start()

    def send(self, action, value):
        if not (self.worker and self.is_connected):
            self.connection.setText('请先连接音响'); return
        if action not in ('scene','refresh'): self.studio.stop_all()
        self.studio.busy=True
        self.set_enabled(False); self.connection.setText('正在与音响同步…'); self.worker.send(action,value)

    def style_connection_action(self,connected):
        self.connect_button.setObjectName('outline' if connected else 'primary')
        self.connect_button.style().unpolish(self.connect_button); self.connect_button.style().polish(self.connect_button)

    def choose_color(self):
        if not self.current: return
        value=self.current.colors.get(self.current.pattern, ())
        if len(value)!=4 or value[0]!=0xc0: return
        chosen=QColorDialog.getColor(QColor(*value[1:]),self,'选择灯光颜色')
        if chosen.isValid(): self.send('color',(self.current.pattern,(0xc0,chosen.red(),chosen.green(),chosen.blue())))

    def eq_values(self):
        if len(self.eq_original_gains)!=len(self.eq_sliders):
            return [slider.value()/2 for slider in self.eq_sliders]
        return [slider.value()/2 if i in self.eq_dirty else self.eq_original_gains[i]
                for i,slider in enumerate(self.eq_sliders)]

    def eq_is_dirty(self):
        if len(self.eq_original_gains)!=len(self.eq_sliders): return False
        return any(abs(v-o)>1e-9 for v,o in zip(self.eq_values(),self.eq_original_gains))

    def refresh_eq_state(self):
        values=tuple(self.eq_values()); dirty=self.eq_is_dirty()
        matched=None
        for button,gains in zip(self.recommended_buttons,self.recommended_gains):
            hit=all(abs(v-g)<1e-9 for v,g in zip(values,gains))
            button.setChecked(hit)
            if hit: matched=button.text()
        usable=self.is_connected and self.eq_loaded
        self.eq_apply.setEnabled(usable and dirty)
        self.eq_apply.setText('应用均衡器' if dirty or not usable else '已应用')
        if not self.eq_loaded:
            self.eq_state.setText('连接音响后读取')
        elif dirty:
            self.eq_state.setText((f'{matched}（未应用）' if matched else '自定义（未应用）')+' · 有未应用的更改')
        elif matched:
            self.eq_state.setText(f'当前：{matched} · 已应用')
        else:
            self.eq_state.setText('当前：自定义 · 已应用')

    def apply_recommended(self,gains):
        if not self.is_connected or not self.eq_loaded:
            self.connection.setText('连接音响并读取均衡器后再应用预设'); return
        for button,preset in zip(self.recommended_buttons,self.recommended_gains):
            button.setChecked(tuple(gains)==preset)
        self.send('equalizer',list(gains))

    def eq_changed(self,index,value,target):
        self.eq_dirty.add(index)
        target.setText(f'{value/2:+.1f} dB')
        self.refresh_eq_state()

    def reset_eq(self):
        # Zero the sliders only; writing to the speaker still goes
        # through the single 应用均衡器 commit, like manual edits.
        for slider in self.eq_sliders:
            slider.blockSignals(True); slider.setValue(0); slider.blockSignals(False)
        self.eq_dirty=set(range(len(self.eq_sliders)))
        for _,value in self.eq_labels: value.setText('+0.0 dB')
        self.refresh_eq_state()

    def apply_eq(self):
        if len(self.eq_original_gains)!=len(self.eq_sliders):
            self.connection.setText('连接音响并读取均衡器后再应用'); return
        self.send('equalizer',self.eq_values())

    def load_saved_presets(self):
        try:
            items=presets.load()
        except ValueError as exc:
            # Do not keep stale presets selectable when the file is corrupt.
            self.saved_combo.clear(); self.saved_combo.addItem('选择已保存的配置',None)
            self.saved_combo.setEnabled(False); self.saved_apply.setEnabled(False)
            self.saved_delete.setEnabled(False)
            self.connection.setText(str(exc)); return
        self.saved_combo.clear(); self.saved_combo.addItem('选择已保存的配置',None)
        for item in items: self.saved_combo.addItem(item['name'],item['gains'])
        self.saved_combo.setEnabled(bool(items))
        self.saved_apply.setEnabled(self.is_connected and self.eq_loaded and bool(items))
        self.saved_delete.setEnabled(bool(items))

    def save_eq(self):
        if len(self.eq_original_gains)!=len(self.eq_sliders):
            self.connection.setText('连接音响并读取均衡器后再保存配置'); return
        name,accepted=QInputDialog.getText(self,'保存均衡器','为当前配置起个名字：')
        if not accepted: return
        values=[s.value()/2 if i in self.eq_dirty else self.eq_original_gains[i] for i,s in enumerate(self.eq_sliders)]
        try: presets.save_new(name,values)
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,'无法保存配置',str(exc)); return
        self.load_saved_presets(); self.saved_combo.setCurrentIndex(self.saved_combo.count()-1)
        self.connection.setText('配置已保存在此电脑')

    def apply_saved(self):
        values=self.saved_combo.currentData()
        if values is None:
            self.connection.setText('请先选择已保存的配置'); return
        self.send('equalizer',values)

    def delete_eq(self):
        if self.saved_combo.currentData() is None:
            self.connection.setText('请先选择要删除的配置'); return
        name=self.saved_combo.currentText()
        if QMessageBox.question(self,'删除均衡器配置',f'确定删除本机保存的“{name}”吗？') != QMessageBox.Yes: return
        try: presets.delete(name)
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,'无法删除配置',str(exc)); return
        self.load_saved_presets(); self.connection.setText('本机配置已删除')

    def set_enabled(self, enabled):
        for widget in [self.light_button,self.refresh,*self.standby_buttons.values()]: widget.setEnabled(enabled)
        # With the light off, brightness/pattern/colour controls have no
        # effect on the speaker, so grey them out instead of letting
        # the user tweak dead controls.
        light_on=bool(self.current and self.current.enabled)
        for widget in [self.slider,*self.patterns.values(),*self.speed_buttons.values(),*self.area_buttons.values()]:
            widget.setEnabled(enabled and light_on)
        self.color_button.setEnabled(False)
        self.restore_button.setEnabled(enabled and self.has_snapshot)
        for widget in [self.eq_reset,self.saved_save,*self.eq_sliders,*self.recommended_buttons]: widget.setEnabled(enabled and self.eq_loaded)
        self.refresh_eq_state()
        # Saved EQ presets are local data: browsing and deleting them must
        # not require a speaker connection.
        self.saved_combo.setEnabled(self.saved_combo.count()>1)
        self.saved_apply.setEnabled(enabled and self.eq_loaded and self.saved_combo.count()>1)
        self.saved_delete.setEnabled(self.saved_combo.count()>1)
        if enabled and self.current and self.current.enabled:
            for ident,b in self.patterns.items(): b.setEnabled(ident in self.current.pattern_brightness)
            color=self.current.colors.get(self.current.pattern, ())
            self.color_button.setEnabled(len(color)==4 and color[0]==0xc0)

    def on_event(self, kind, data):
        if kind=='status': self.connection.setText(data)
        elif kind=='error':
            self.connection.setText(data)
            if self.studio.running or self.studio.screen_running or self.studio.play_steps:
                self.studio.stop_all(); self.studio.operation.setText('自动控制已停止：'+data)
        elif kind=='connected':
            self.is_connected=True; self._busy=False; self._stopping=False; self.side_status.setText('●  已连接'); self.side_status.setStyleSheet('color:#36a76c;'); self.studio.set_connected(True); self.connect_button.setEnabled(True); self.connect_button.setText('断开连接'); self.style_connection_action(True); self.connection.setText(''); self.device_status_value.setText('已连接'); self.set_enabled(True); self.refresh_volume()
        elif kind=='snapshot':
            self.has_snapshot=bool(data); self.restore_button.setEnabled(self.is_connected and self.has_snapshot)
        elif kind=='busy': self._busy=bool(data); self.studio.busy=data; self.set_enabled(not data and self.is_connected)
        elif kind=='scene_result':
            self.studio.scene_result(data)
        elif kind=='stale':
            self.current=None; self.is_connected=False; self._busy=False
            self.eq_loaded=False; self.eq_original_gains=[]; self.eq_dirty.clear()
            self.hero_text.setText('音响状态未确认，请断开后重新连接'); self.set_enabled(False)
        elif kind=='disconnected':
            self.is_connected=False; self.has_snapshot=False; self._busy=False; self._stopping=False
            # Forget per-session device state: stale EQ/light values must
            # not become editable again on the next connection before
            # they are re-read.
            self.current=None; self.eq_loaded=False; self.eq_original_gains=[]; self.eq_dirty.clear()
            self.device_light_value.setText('连接后读取'); self.device_standby_value.setText('连接后读取')
            self.hero_text.setText('连接音响后，即可读取当前氛围')
            self.light_button.setText('○  灯光已关闭'); self.light_button.setChecked(False)
            for b in self.standby_buttons.values(): b.setChecked(False)
            self.device_status_value.setText('等待连接'); self.side_status.setText('●  等待连接'); self.side_status.setStyleSheet(''); self.studio.set_connected(False); self.studio.busy=False; self.set_enabled(False); self.connect_button.setEnabled(True); self.connect_button.setText('连接音响'); self.style_connection_action(False)
            if self.connection.text().startswith(('已同步','正在断开')) or not self.connection.text(): self.connection.setText('连接已断开')
        elif kind=='light':
            self.current=data
            self.studio.update_light(data)
            if not self.slider.isSliderDown():
                self.slider.blockSignals(True); self.slider.setValue(data.brightness); self.slider.blockSignals(False); self.brightness_value.setText(f'{data.brightness}%')
            self.light_button.setText('●  灯光已开启' if data.enabled else '○  灯光已关闭'); self.light_button.setChecked(data.enabled); self.art.set_lighting(data)
            self.device_light_value.setText(PATTERNS.get(data.pattern,'当前灯效') if data.enabled else '已关闭')
            self.hero_text.setText(f'{PATTERNS.get(data.pattern,"当前灯效")}  ·  亮度 {data.brightness}%  ·  {AREAS.get(data.element,"灯光")}' if data.enabled else '灯光已关闭')
            color=data.colors.get(data.pattern, ())
            if len(color)==4 and color[0]==0xc0:
                hex_color='#%02x%02x%02x'%tuple(color[1:])
                self.color_button.setIcon(color_icon(hex_color)); self.color_button.setIconSize(QSize(17,17))
                self.color_button.setText(f'颜色 {hex_color}')
                self.color_hint.setText('当前模式支持自定义颜色')
            else:
                self.color_button.setIcon(color_icon('#c9cbd2')); self.color_button.setIconSize(QSize(17,17))
                self.color_button.setText('选择颜色')
                self.color_hint.setText('当前模式不支持自定义颜色，换个模式再试')
            if self.is_connected: self.set_enabled(True)
            for ident,b in self.patterns.items(): b.setChecked(ident==data.pattern)
            for ident,b in self.speed_buttons.items(): b.setChecked(ident==data.dynamics)
            for ident,b in self.area_buttons.items(): b.setChecked(ident==data.element)
        elif kind=='equalizer':
            self.eq_loaded=len(data)==len(self.eq_sliders)
            self.eq_original_gains=[band[1] for band in data]; self.eq_dirty.clear()
            for (hz,val), slider, band in zip(self.eq_labels,self.eq_sliders,data):
                freq,gain,_,_=band; hz.setText(f'{freq/1000:g} kHz' if freq>=1000 else f'{freq:g} Hz'); val.setText(f'{gain:+.1f} dB'); slider.blockSignals(True); slider.setValue(round(gain*2)); slider.blockSignals(False)
            self.refresh_eq_state()
            if self.is_connected: self.set_enabled(not self._busy)
        elif kind=='standby':
            setting,remaining=data; self.device_standby_value.setText(STANDBY.get(setting,f'{setting} 秒'))
            for seconds,b in self.standby_buttons.items(): b.setChecked(seconds==setting)

    def closeEvent(self, event):
        self.studio.stop_all()
        self.bridge.close()
        if self.worker and self.worker.isRunning(): self.worker.shutdown(); self.worker.wait(10000)
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adjust_layout()

    def adjust_layout(self):
        if hasattr(self, 'page_row'):
            compact = self.width() < 1050
            if compact!=self.lighting_compact:
                reverse_pair(self.page_row); self.lighting_compact=compact
            self.page_row.setDirection(QBoxLayout.TopToBottom if compact else QBoxLayout.LeftToRight)
            self.hero.setMaximumHeight(250 if compact else 16777215)
            self.stack.updateGeometry()


async def run_diagnostic(path):
    """One bounded device-read test, suitable for checking a packaged build."""
    result={'connected':False}
    session=AuraSession()
    try:
        await session.connect()
        result.update(connected=True, light_on=session.light.enabled,
                      brightness=session.light.brightness, pattern=session.light.pattern)
        result['equalizer_bands']=len(await session.read_equalizer())
        result['standby_seconds']=(await session.read_standby())[0]
    except Exception as exc:
        result['error']=str(exc) or type(exc).__name__
    finally:
        await session.close()
        with open(path,'w',encoding='utf-8') as output:
            json.dump(result, output, ensure_ascii=False)
    return 0 if result.get('connected') and 'error' not in result else 1

def check_runtime(path):
    result={}
    for name in ('numpy','soundcard','winsdk.windows.media.control','pycaw.pycaw','comtypes'):
        try: __import__(name); result[name]='ok'
        except Exception as exc: result[name]=str(exc) or type(exc).__name__
    with open(path,'w',encoding='utf-8') as output: json.dump(result,output,ensure_ascii=False)
    return 0 if all(value=='ok' for value in result.values()) else 1

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--diagnose':
        sys.exit(asyncio.run(run_diagnostic(sys.argv[2])))
    if len(sys.argv)==3 and sys.argv[1]=='--check-runtime':
        sys.exit(check_runtime(sys.argv[2]))
    app=QApplication(sys.argv); app.setApplicationName('Aura Studio Companion'); app.setStyleSheet(STYLE); window=MainWindow(); window.show(); sys.exit(app.exec())
