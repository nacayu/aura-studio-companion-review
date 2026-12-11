"""Aura Studio 5 Windows companion. Real device state is the source of truth."""
import asyncio
import concurrent.futures
import json
import os
import sys
from PySide6.QtCore import Qt, QThread, Signal, QRectF, QSize
from PySide6.QtGui import QColor, QPainter, QPen, QLinearGradient, QRadialGradient, QPainterPath, QFont, QIcon
from PySide6.QtWidgets import (QApplication, QWidget, QMainWindow, QHBoxLayout,
    QVBoxLayout, QGridLayout, QFrame, QLabel, QPushButton, QSlider,
    QStackedWidget, QSizePolicy, QScrollArea, QBoxLayout, QColorDialog,
    QComboBox, QInputDialog, QMessageBox)
from transport import AuraSession
from art import SpeakerArt, PALETTES
import presets
import bridge
from control import apply_scene
from dataclasses import asdict
from studio import Studio
import scenes

PATTERNS = {16:'海洋', 17:'极光', 18:'繁花', 19:'日出', 20:'壁炉', 21:'纯色'}
AREAS = {1:'全部灯光', 2:'仅核心', 3:'仅投影'}
SPEEDS = {1:'舒缓', 2:'均衡', 3:'活跃'}
STANDBY = {0:'从不', 600:'10 分钟', 3600:'1 小时', 7200:'2 小时', 14400:'4 小时'}

from design import STYLE, navigation_icon, color_icon, ComboBox as QComboBox, AdaptiveStack, reverse_pair


class Worker(QThread):
    event = Signal(str, object)
    def __init__(self):
        super().__init__()
        self.loop = None
        self.actions = None
        self.task = None
        self.session_ready = False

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
            await session.connect()
            self.session_ready = True
            self.event.emit('connected', None)
            for reader in (session.read_equalizer, session.read_standby):
                try:
                    await reader()
                except Exception:
                    pass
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
                    elif action == 'scene':
                        result=await apply_scene(session,value)
                        self.event.emit('scene_result',result)
                    elif action == 'remote_status':
                        bands=await session.read_equalizer()
                        result={'model':'Aura Studio 5','lighting':asdict(session.light),
                                'equalizer':[{'frequency_hz':b[0],'gain_db':b[1]} for b in bands],
                                'equalizer_category':session.equalizer_payload[0],
                                'auto_standby_seconds':(await session.read_standby())[0]}
                    elif action == 'refresh':
                        await session.refresh()
                        for reader in (session.read_equalizer, session.read_standby):
                            try: await reader()
                            except Exception: pass
                    if future and not future.done(): future.set_result(result if action in ('scene','remote_status','equalizer','standby') else {'confirmed':True})
                    self.event.emit('status', '已同步音响状态')
                except Exception as exc:
                    if future and not future.done(): future.set_exception(exc)
                    self.event.emit('error', '操作未确认：' + (str(exc) or type(exc).__name__))
                    try:
                        await session.refresh()
                        if action == 'equalizer': await session.read_equalizer()
                        if action == 'standby': await session.read_standby()
                    except Exception:
                        self.event.emit('stale', None)
                finally:
                    self.event.emit('busy', False)
        finally:
            self.session_ready = False
            await session.close()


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
    def __init__(self,settings=None):
        super().__init__(); self.worker=None; self.current=None; self.is_connected=False; self.eq_loaded=False; self.eq_original_gains=[]; self.eq_dirty=set()
        self.setWindowTitle('AURA · 琉璃 5 控制'); self.resize(1240,800); self.setMinimumSize(760,560)
        root=QWidget(); root.setObjectName('main'); self.setCentralWidget(root)
        outer=QHBoxLayout(root); outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)
        side=QWidget(); side.setObjectName('sidebar'); side.setFixedWidth(205); sl=QVBoxLayout(side); sl.setContentsMargins(16,27,16,18); sl.setSpacing(4)
        sl.addWidget(label('AURA', 'brand')); sl.addWidget(label('STUDIO COMPANION', 'brandSub')); sl.addSpacing(36)
        sl.addWidget(label('  我的空间', 'sideLabel')); sl.addSpacing(7)
        self.stack=AdaptiveStack(); self.nav=[]
        for idx, name in enumerate(['灯光与氛围','声音与均衡器','设备与设置','AI 氛围工作室']):
            b=QPushButton(name); b.setObjectName('nav'); b.setIcon(navigation_icon(idx)); b.setIconSize(QSize(19,19)); b.setCheckable(True); b.clicked.connect(lambda checked=False, i=idx:self.navigate(i)); sl.addWidget(b); self.nav.append(b)
        sl.addStretch(); device_tile=QFrame(); device_tile.setObjectName('sidebarCard'); dt=QVBoxLayout(device_tile); dt.setContentsMargins(14,13,14,13); dt.setSpacing(4); dt.addWidget(label('AURA STUDIO 5','sidebarDevice')); self.side_status=label('●  等待连接','small'); dt.addWidget(self.side_status); sl.addWidget(device_tile); outer.addWidget(side)
        content=QWidget(); layout=QVBoxLayout(content); layout.setContentsMargins(38,29,38,26); layout.setSpacing(12)
        head=QHBoxLayout(); namecol=QVBoxLayout(); namecol.setSpacing(4); namecol.addWidget(label('AURA STUDIO 5  /  COMPANION','eyebrow')); self.page_title=label('灯光与氛围','title'); namecol.addWidget(self.page_title); head.addLayout(namecol,1)
        self.connect_button=QPushButton('连接音响'); self.connect_button.setObjectName('primary'); self.connect_button.clicked.connect(self.toggle_connection); head.addWidget(self.connect_button); layout.addLayout(head)
        self.connection=label('等待连接 · 首次使用请先在 Windows 蓝牙设置中配对音响','subtitle'); layout.addWidget(self.connection)
        self.stack.addWidget(self.lighting_page()); self.stack.addWidget(self.sound_page()); self.stack.addWidget(self.device_page())
        self.studio=Studio(settings=settings); self.studio.apply.connect(lambda scene:self.send('scene',scene)); self.stop_automatic.connect(self.studio.stop_all); self.play_remote_work.connect(self.start_remote_work); self.studio_remote.connect(self.handle_studio_remote); self.stack.addWidget(self.studio)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame); scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); scroll.setStyleSheet('QScrollArea {background:transparent; border:0;}'); scroll.setWidget(self.stack); layout.addWidget(scroll,1); outer.addWidget(content,1)
        self.navigate(0); self.set_enabled(False)
        self.load_saved_presets()
        self.bridge=bridge.Bridge(self.bridge_dispatch)

    def bridge_dispatch(self, request):
        if not isinstance(request,dict): raise ValueError('无效请求')
        action=request.get('action'); payload=request.get('payload')
        if action in ('studio_state','music_start','screen_start','automatic_stop'):
            future=concurrent.futures.Future(); self.studio_remote.emit(action,future)
            try: return future.result(timeout=5)
            except concurrent.futures.TimeoutError as exc: future.cancel(); raise RuntimeError('桌面应用无响应') from exc
        if action not in ('remote_status','scene','equalizer','standby','play_work'): raise ValueError('不支持的操作')
        if not self.worker or not self.is_connected: raise RuntimeError('请先在桌面应用连接音响')
        if action=='play_work':
            work=scenes.validate_work(payload); future=concurrent.futures.Future(); self.play_remote_work.emit(work,future)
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

    def navigate(self, idx):
        self.stack.setCurrentIndex(idx)
        self.stack.updateGeometry()
        self.page_title.setText(('灯光与氛围','声音与均衡器','设备与设置','AI 氛围工作室')[idx])
        for i,b in enumerate(self.nav): b.setChecked(i==idx)
        self.adjust_layout()

    def lighting_page(self):
        page=QWidget(); row=QBoxLayout(QBoxLayout.LeftToRight, page); self.page_row=row; self.lighting_compact=False; row.setContentsMargins(0,5,0,0); row.setSpacing(16)
        hero=QFrame(); self.hero=hero; hero.setObjectName('hero'); hl=QVBoxLayout(hero); hl.setContentsMargins(25,24,25,22)
        hl.addWidget(label('YOUR AMBIENCE','eyebrow')); hl.addWidget(label('光，跟随此刻','sectionTitle')); self.art=SpeakerArt(); hl.addWidget(self.art,1)
        self.hero_text=label('连接音响后，即可读取当前氛围','muted'); hl.addWidget(self.hero_text); hl.addWidget(label('拖动旋转模型 · 光影根据设置模拟','small')); row.addWidget(hero, 4)
        right=QVBoxLayout(); right.setSpacing(14)
        controls=card(); cl=QVBoxLayout(controls); cl.setContentsMargins(22,19,22,19); cl.setSpacing(10)
        top=QHBoxLayout(); t=QVBoxLayout(); t.addWidget(label('灯光控制','sectionTitle')); t.addWidget(label('调节你此刻的空间氛围','small')); top.addLayout(t,1); self.light_button=QPushButton('开启灯光'); self.light_button.setObjectName('outline'); self.light_button.clicked.connect(lambda:self.send('switch',not self.current.enabled)); top.addWidget(self.light_button); cl.addLayout(top)
        r=QHBoxLayout(); r.addWidget(label('亮度','muted')); r.addStretch(); self.brightness_value=label('--','value'); r.addWidget(self.brightness_value); cl.addLayout(r)
        self.slider=QSlider(Qt.Horizontal); self.slider.setRange(0,100); self.slider.valueChanged.connect(lambda v:self.brightness_value.setText(f'{v}%')); self.slider.sliderReleased.connect(lambda:self.send('brightness',self.slider.value())); cl.addWidget(self.slider)
        cl.addWidget(label('光影模式','muted')); grid=QGridLayout(); grid.setSpacing(7); self.patterns={}
        for n,(ident,name) in enumerate(PATTERNS.items()):
            b=QPushButton(name); b.setObjectName('pattern'); b.setCheckable(True)
            b.setIcon(color_icon(PALETTES[ident][0])); b.setIconSize(QSize(17,17))
            b.clicked.connect(lambda checked=False, i=ident:self.send('pattern',i)); self.patterns[ident]=b; grid.addWidget(b,n//3,n%3)
        cl.addLayout(grid)
        color_row=QHBoxLayout(); color_row.addWidget(label('灯光颜色','muted')); color_row.addStretch(); self.color_chip=label('●','value'); color_row.addWidget(self.color_chip); self.color_button=QPushButton('选择颜色'); self.color_button.setObjectName('outline'); self.color_button.clicked.connect(self.choose_color); color_row.addWidget(self.color_button); cl.addLayout(color_row); controls.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Maximum); right.addWidget(controls)
        detail=card(); dl=QVBoxLayout(detail); dl.setContentsMargins(22,18,22,18); dl.setSpacing(9)
        dl.addWidget(label('光影细节','sectionTitle')); dl.addWidget(label('动态强度','muted')); self.speed_buttons=self.button_row(dl,SPEEDS,'dynamics')
        dl.addWidget(label('灯光区域','muted')); self.area_buttons=self.button_row(dl,AREAS,'element'); detail.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Maximum); right.addWidget(detail); right.addStretch(); row.addLayout(right,6); return page

    def button_row(self, layout, options, action):
        row=QHBoxLayout(); buttons={}
        for n,(ident,name) in enumerate(options.items()):
            b=QPushButton(name); b.setObjectName('outline'); b.setCheckable(True)
            b.clicked.connect(lambda checked=False,i=ident:self.send(action,i)); row.addWidget(b); buttons[ident]=b
        layout.addLayout(row); return buttons

    def sound_page(self):
        page=QWidget(); layout=QVBoxLayout(page); layout.setContentsMargins(0,8,0,0)
        c=card(); l=QVBoxLayout(c); l.setContentsMargins(28,26,28,28); l.addWidget(label('声音与均衡器','sectionTitle')); l.addWidget(label('轻轻调整每个频段，找到属于你的声音。','muted')); l.addSpacing(20)
        l.addWidget(label('一键推荐  ·  应用自定义音效','muted'))
        suggestions=QGridLayout(); suggestions.setSpacing(7); self.recommended_buttons=[]
        for i,(name,gains) in enumerate(presets.RECOMMENDED.items()):
            b=QPushButton(name); b.setObjectName('outline'); b.clicked.connect(lambda checked=False,g=gains:self.send('equalizer',list(g))); suggestions.addWidget(b,i//3,i%3); self.recommended_buttons.append(b)
        l.addLayout(suggestions); l.addSpacing(12)
        self.eq_grid=QHBoxLayout(); self.eq_labels=[]; self.eq_sliders=[]
        eq_colors=('#80a9f1','#7fa5ee','#809ee8','#8898df','#9093d9','#9b91d4','#a68fce')
        for index,hue in enumerate(eq_colors):
            col=QVBoxLayout(); hz=label('—','muted'); val=label('—','eqValue'); slider=QSlider(Qt.Vertical); slider.setRange(-12,12); slider.setTickInterval(1); slider.setMinimumHeight(140); slider.setMaximumHeight(180); slider.setValue(0)
            slider.setStyleSheet(f'QSlider::add-page:vertical {{ background:{hue}; border-radius:4px; }}')
            slider.valueChanged.connect(lambda v, target=val, i=index:self.eq_changed(i,v,target))
            col.addWidget(val,alignment=Qt.AlignHCenter); col.addWidget(slider,0,alignment=Qt.AlignHCenter); col.addWidget(hz,alignment=Qt.AlignHCenter)
            self.eq_grid.addLayout(col); self.eq_labels.append((hz,val)); self.eq_sliders.append(slider)
        l.addLayout(self.eq_grid); l.addSpacing(12)
        actions=QHBoxLayout(); self.eq_reset=QPushButton('全部归零'); self.eq_reset.setObjectName('outline'); self.eq_reset.clicked.connect(self.reset_eq); actions.addWidget(self.eq_reset); actions.addStretch()
        self.eq_apply=QPushButton('应用均衡器'); self.eq_apply.setObjectName('primary'); self.eq_apply.clicked.connect(self.apply_eq); actions.addWidget(self.eq_apply); l.addLayout(actions)
        saved=QHBoxLayout(); self.saved_combo=QComboBox(); self.saved_combo.addItem('选择已保存的配置',None); saved.addWidget(self.saved_combo,1)
        self.saved_apply=QPushButton('应用配置'); self.saved_apply.setObjectName('outline'); self.saved_apply.clicked.connect(self.apply_saved); saved.addWidget(self.saved_apply)
        self.saved_delete=QPushButton('删除'); self.saved_delete.setObjectName('outline'); self.saved_delete.clicked.connect(self.delete_eq); saved.addWidget(self.saved_delete)
        self.saved_save=QPushButton('保存当前'); self.saved_save.setObjectName('outline'); self.saved_save.clicked.connect(self.save_eq); saved.addWidget(self.saved_save); l.addLayout(saved)
        l.addWidget(label('手动拖动后点击应用；推荐为自定义曲线，个人配置保存在本机。','small')); c.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Maximum); layout.addWidget(c); layout.addStretch(); return page

    def device_page(self):
        page=QWidget(); layout=QVBoxLayout(page); layout.setContentsMargins(0,8,0,0); layout.setSpacing(14)
        info=card(); info.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Maximum); il=QVBoxLayout(info); il.setContentsMargins(25,22,25,22); il.setSpacing(8)
        il.addWidget(label('设备信息','sectionTitle')); il.addWidget(label('型号','muted')); il.addWidget(label('Harman Kardon Aura Studio 5','value')); layout.addWidget(info)
        c=card(); c.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Maximum); l=QVBoxLayout(c); l.setContentsMargins(25,22,25,22); l.setSpacing(10)
        l.addWidget(label('自动待机','sectionTitle')); self.standby=label('连接后读取','muted'); l.addWidget(self.standby); l.addWidget(label('音响没有播放或操作时，按此时间进入待机。','small'))
        standby_grid=QGridLayout(); self.standby_buttons={}
        for n,(seconds,title) in enumerate(STANDBY.items()):
            b=QPushButton(title); b.setObjectName('outline'); b.setCheckable(True); b.clicked.connect(lambda checked=False,s=seconds:self.send('standby',s)); standby_grid.addWidget(b,n//3,n%3); self.standby_buttons[seconds]=b
        l.addLayout(standby_grid); layout.addWidget(c)
        maintenance=card(); maintenance.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Maximum); ml=QVBoxLayout(maintenance); ml.setContentsMargins(25,22,25,22); ml.setSpacing(10)
        ml.addWidget(label('设备维护','sectionTitle')); ml.addWidget(label('固件更新和多音响连接仍需使用官方手机 App。','small')); self.refresh=QPushButton('刷新设备状态'); self.refresh.setObjectName('outline'); self.refresh.clicked.connect(lambda:self.send('refresh',None)); ml.addWidget(self.refresh,alignment=Qt.AlignLeft); layout.addWidget(maintenance); layout.addStretch(); return page

    def toggle_connection(self):
        if self.worker and self.worker.isRunning():
            self.worker.send('stop'); self.connection.setText('正在断开连接…'); return
        self.connect_button.setEnabled(False); self.worker=Worker(); self.worker.event.connect(self.on_event); self.worker.start()

    def send(self, action, value):
        if self.worker and self.is_connected:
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

    def eq_changed(self,index,value,target):
        self.eq_dirty.add(index)
        target.setText(f'{value/2:+.1f} dB')

    def reset_eq(self):
        for slider in self.eq_sliders: slider.setValue(0)
        self.eq_dirty=set(range(len(self.eq_sliders)))
        for _,value in self.eq_labels: value.setText('+0.0 dB')

    def apply_eq(self):
        if len(self.eq_original_gains)!=len(self.eq_sliders): return
        values=[slider.value()/2 if i in self.eq_dirty else self.eq_original_gains[i] for i,slider in enumerate(self.eq_sliders)]
        self.send('equalizer',values)

    def load_saved_presets(self):
        try:
            items=presets.load()
        except ValueError as exc:
            self.connection.setText(str(exc)); return
        self.saved_combo.clear(); self.saved_combo.addItem('选择已保存的配置',None)
        for item in items: self.saved_combo.addItem(item['name'],item['gains'])
        self.saved_apply.setEnabled(self.is_connected and self.eq_loaded and bool(items))
        self.saved_delete.setEnabled(self.is_connected and self.eq_loaded and bool(items))

    def save_eq(self):
        if len(self.eq_original_gains)!=len(self.eq_sliders): return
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
            self.connection.setText('请先选择已保存的配置'); return
        name=self.saved_combo.currentText()
        if QMessageBox.question(self,'删除均衡器配置',f'确定删除本机保存的“{name}”吗？') != QMessageBox.Yes: return
        try: presets.delete(name)
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,'无法删除配置',str(exc)); return
        self.load_saved_presets(); self.connection.setText('本机配置已删除')

    def set_enabled(self, enabled):
        for widget in [self.light_button,self.slider,self.refresh,self.color_button,*self.patterns.values(),*self.speed_buttons.values(),*self.area_buttons.values(),*self.standby_buttons.values()]: widget.setEnabled(enabled)
        for widget in [self.eq_apply,self.eq_reset,self.saved_combo,self.saved_save,*self.eq_sliders,*self.recommended_buttons]: widget.setEnabled(enabled and self.eq_loaded)
        self.saved_apply.setEnabled(enabled and self.eq_loaded and self.saved_combo.count()>1)
        self.saved_delete.setEnabled(enabled and self.eq_loaded and self.saved_combo.count()>1)
        if enabled and self.current:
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
            self.is_connected=True; self.side_status.setText('●  已连接'); self.side_status.setStyleSheet('color:#36a76c;'); self.studio.set_connected(True); self.connect_button.setEnabled(True); self.connect_button.setText('断开连接'); self.style_connection_action(True); self.connection.setText('已连接 · 控制通道可用'); self.set_enabled(True)
        elif kind=='busy': self.studio.busy=data; self.set_enabled(not data and self.is_connected)
        elif kind=='scene_result':
            self.studio.scene_result(data)
        elif kind=='stale':
            self.current=None; self.is_connected=False; self.hero_text.setText('音响状态未确认，请断开后重新连接'); self.set_enabled(False)
        elif kind=='disconnected':
            self.is_connected=False; self.side_status.setText('●  等待连接'); self.side_status.setStyleSheet(''); self.studio.set_connected(False); self.studio.busy=False; self.set_enabled(False); self.connect_button.setEnabled(True); self.connect_button.setText('连接音响'); self.style_connection_action(False)
            if self.connection.text().startswith(('已连接','已同步','正在断开')): self.connection.setText('连接已断开')
        elif kind=='light':
            self.current=data
            self.studio.update_light(data)
            if not self.slider.isSliderDown():
                self.slider.blockSignals(True); self.slider.setValue(data.brightness); self.slider.blockSignals(False); self.brightness_value.setText(f'{data.brightness}%')
            self.light_button.setText('关闭灯光' if data.enabled else '开启灯光'); self.light_button.setChecked(data.enabled); self.art.set_lighting(data)
            self.hero_text.setText(f'{PATTERNS.get(data.pattern,"当前灯效")}  ·  亮度 {data.brightness}%  ·  {AREAS.get(data.element,"灯光")}' if data.enabled else '灯光已关闭')
            color=data.colors.get(data.pattern, ())
            if len(color)==4 and color[0]==0xc0: self.color_chip.setStyleSheet(f'color: #{color[1]:02x}{color[2]:02x}{color[3]:02x}; font-size:20px;')
            else: self.color_chip.setStyleSheet('color:#b7c4b8; font-size:20px;')
            for ident,b in self.patterns.items(): b.setChecked(ident==data.pattern)
            for ident,b in self.speed_buttons.items(): b.setChecked(ident==data.dynamics)
            for ident,b in self.area_buttons.items(): b.setChecked(ident==data.element)
        elif kind=='equalizer':
            self.eq_loaded=len(data)==len(self.eq_sliders)
            self.eq_original_gains=[band[1] for band in data]; self.eq_dirty.clear()
            for (hz,val), slider, band in zip(self.eq_labels,self.eq_sliders,data):
                freq,gain,_,_=band; hz.setText(f'{freq/1000:g} kHz' if freq>=1000 else f'{freq:g} Hz'); val.setText(f'{gain:+.1f} dB'); slider.blockSignals(True); slider.setValue(round(gain*2)); slider.blockSignals(False)
            if self.is_connected: self.set_enabled(True)
        elif kind=='standby':
            setting,remaining=data; self.standby.setText('当前：'+STANDBY.get(setting,f'{setting} 秒'))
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
    for name in ('numpy','soundcard','winsdk.windows.media.control'):
        try: __import__(name); result[name]='ok'
        except Exception as exc: result[name]=str(exc) or type(exc).__name__
    with open(path,'w',encoding='utf-8') as output: json.dump(result,output,ensure_ascii=False)
    return 0 if all(value=='ok' for value in result.values()) else 1

def asset_path(name):
    base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--diagnose':
        sys.exit(asyncio.run(run_diagnostic(sys.argv[2])))
    if len(sys.argv)==3 and sys.argv[1]=='--check-runtime':
        sys.exit(check_runtime(sys.argv[2]))
    app=QApplication(sys.argv)
    app.setApplicationName('Aura Studio Companion')
    app.setWindowIcon(QIcon(asset_path('assets/aura-studio-companion.png')))
    app.setStyleSheet(STYLE); window=MainWindow(); window.show(); sys.exit(app.exec())
