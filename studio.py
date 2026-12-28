"""Opt-in music, scene studio and local scheduling widgets."""
import json
import re
import time
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, Signal, QTime, QSettings, QRectF
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen, QLinearGradient, QRadialGradient
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QBoxLayout,QGridLayout,QFrame,QLabel,QPushButton,
    QComboBox,QSlider,QLineEdit,QSpinBox,QTimeEdit,QCheckBox,QListWidget,QFileDialog,QMessageBox,QTabWidget,QColorDialog,QScrollArea,QSizePolicy)
import music
import scenes
from art import SpeakerArt
from design import color_icon, reverse_pair, ComboBox as QComboBox, SpinBox as QSpinBox, TimeEdit as QTimeEdit

def text(value,kind=None):
    w=QLabel(value); w.setWordWrap(True)
    if kind: w.setObjectName(kind)
    return w

def button(title, primary=False):
    b=QPushButton(title); b.setObjectName('primary' if primary else 'outline'); b.setFixedHeight(40); return b

def panel():
    f=QFrame(); f.setObjectName('card'); return f

class ScreenVisual(QWidget):
    """Illustrative screen and ambient glow; never contains captured pixels."""
    def __init__(self):
        super().__init__(); self.setMinimumHeight(180); self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
    def paintEvent(self,_):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        w=self.width(); h=self.height(); cx=w/2; cy=h/2
        glow=QRadialGradient(cx,cy, min(w,h)*.48); glow.setColorAt(0,QColor(129,132,232,95)); glow.setColorAt(.55,QColor(176,143,229,45)); glow.setColorAt(1,QColor(170,150,230,0)); p.setPen(Qt.NoPen); p.setBrush(glow); p.drawEllipse(QRectF(cx-min(w,h)*.48,cy-min(w,h)*.48,min(w,h)*.96,min(w,h)*.96))
        width=min(w*.65,250); height=width*.6; x=cx-width/2; y=cy-height/2-9
        p.setPen(QPen(QColor('#70718a'),1)); p.setBrush(QColor('#252636')); p.drawRoundedRect(QRectF(x,y,width,height),12,12)
        gradient=QLinearGradient(x,y,x+width,y+height); gradient.setColorAt(0,QColor('#788be5')); gradient.setColorAt(.55,QColor('#bb9fd5')); gradient.setColorAt(1,QColor('#f1c1b2'))
        p.setPen(Qt.NoPen); p.setBrush(gradient); p.drawRoundedRect(QRectF(x+6,y+6,width-12,height-12),7,7)
        p.setPen(QPen(QColor('#85899a'),4,Qt.SolidLine,Qt.RoundCap)); p.drawLine(int(cx),int(y+height),int(cx),int(y+height+15)); p.drawLine(int(cx-24),int(y+height+16),int(cx+24),int(y+height+16))

class ColorPreview(QWidget):
    """Compact live colour block for the workshop editor."""
    def __init__(self):
        super().__init__(); self.color=QColor('#466fa8'); self.brightness=38
        self.setFixedSize(132,86)
    def set_preview(self,color,brightness):
        self.color=QColor(color); self.brightness=max(0,min(100,int(brightness))); self.update()
    def paintEvent(self,_):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        rect=QRectF(1,1,self.width()-2,self.height()-2)
        glow=QRadialGradient(rect.center(),max(rect.width(),rect.height())*.62)
        base=QColor(self.color); base.setAlpha(round(40+self.brightness*1.6))
        glow.setColorAt(0,base); edge=QColor(self.color); edge.setAlpha(0); glow.setColorAt(1,edge)
        p.setPen(Qt.NoPen); p.setBrush(glow); p.drawRoundedRect(rect,14,14)
        core=QColor(self.color); core.setAlpha(round(90+self.brightness*1.65))
        p.setBrush(core)
        p.drawEllipse(QRectF(rect.center().x()-17,rect.center().y()-17,34,34))
        p.setPen(QPen(QColor('#d8d8e0'),1)); p.setBrush(Qt.NoBrush); p.drawRoundedRect(rect,14,14)
        p.end()

class Studio(QWidget):
    apply = Signal(dict)
    audio_event = Signal(object)
    media_event = Signal(object)
    error_event = Signal(str)
    def __init__(self,settings=None):
        super().__init__(); self.connected=False; self.busy=False; self.running=False; self.screen_running=False; self.energy=0.; self.bass=0.; self.high=0.; self.bpm=None; self.current_scene=None; self.media_data=None; self.compact=False
        self.steps=[]; self.play_steps=[]; self.play_index=0; self.deadline=0.; self.step_pending=None; self.last_action=0.; self.last_scene=None; self.snapshot=None
        self.armed=False; self.last_day=''; self.audio=None; self.media=None; self.settings=settings if settings is not None else QSettings('AuraStudioCompanion','AuraStudioCompanion')
        self.audio_event.connect(self.on_audio); self.media_event.connect(self.on_media); self.error_event.connect(self.on_error)
        root=QVBoxLayout(self); root.setContentsMargins(0,0,0,10); root.setSpacing(8)
        tabs=QTabWidget(); tabs.setDocumentMode(True); root.addWidget(tabs,1)
        # Tab bar stays fixed; each page scrolls inside its own tab.
        tabs.addTab(self._scroll(self.music_page()),'音乐随动'); tabs.addTab(self._scroll(self.screen_page()),'屏幕氛围'); tabs.addTab(self._scroll(self.workshop_page()),'灯光工坊'); tabs.addTab(self._scroll(self.automation_page()),'场景与计划')
        row=QHBoxLayout(); self.restore_button=button('恢复自动模式前的灯光'); self.restore_button.setEnabled(False); self.restore_button.clicked.connect(self.restore_light); row.addWidget(self.restore_button); row.addWidget(text('恢复仅保存在本次运行期间。','small')); row.addStretch(); root.addLayout(row)
        self.timer=QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(500)
        self.reload_works()
        self.restore_settings()
        self.set_connected(False)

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

    def music_page(self):
        w=QWidget(); self.music_layout=QBoxLayout(QBoxLayout.LeftToRight,w); self.music_layout.setContentsMargins(0,0,0,0); self.music_layout.setSpacing(14)
        hero=QFrame(); hero.setObjectName('studioHero'); self.music_hero=hero; h=QVBoxLayout(hero); h.setContentsMargins(22,20,22,20)
        h.addWidget(text('音乐随动预览','sectionTitle'))
        self.music_art=SpeakerArt(); h.addWidget(self.music_art,1); h.addWidget(text('拖动旋转模型 · 光影根据设置模拟','small')); self.music_layout.addWidget(hero,4)
        right=panel(); l=QVBoxLayout(right); l.setContentsMargins(24,22,24,22); l.setSpacing(12); self.music_layout.addWidget(right,5)
        l.addWidget(text('音乐随动控制','sectionTitle'))
        l.addWidget(text('分析声音能量并缓慢调整光影。声音仅在本机内存中处理，不录音、不上传。','small'))
        status_bar=QFrame(); status_bar.setObjectName('statusBar'); status_bar.setFixedHeight(52)
        sb=QHBoxLayout(status_bar); sb.setContentsMargins(14,6,14,6); sb.setSpacing(10)
        sb.addWidget(text('♪','value'))
        track_col=QVBoxLayout(); track_col.setSpacing(1)
        self.track=text('未检测到正在播放的曲目','keyValue'); track_col.addWidget(self.track)
        self.track_hint=text('开始播放音乐并开启随动后将在此显示','small'); track_col.addWidget(self.track_hint)
        sb.addLayout(track_col,1); l.addWidget(status_bar)
        self.music_status=text('未开启 · 支持电脑正在播放的声音','muted'); l.addWidget(self.music_status)
        self.capability_note=text('','small'); l.addWidget(self.capability_note)
        row=QHBoxLayout(); row.addWidget(text('声音来源','muted')); self.source=QComboBox(); self.source.addItems(['电脑默认输出','麦克风环境声音']); self.source.setToolTip('麦克风仅在开启音乐随动后使用'); row.addWidget(self.source,1); l.addLayout(row)
        row=QHBoxLayout(); row.addWidget(text('氛围风格','muted')); self.music_style=QComboBox(); self.music_style.addItems(['柔和流动','深海律动','梦幻极光']); row.addWidget(self.music_style,1); l.addLayout(row)
        row=QHBoxLayout(); row.addWidget(text('最高亮度','muted')); self.cap=QSlider(Qt.Horizontal); self.cap.setRange(10,100); self.cap.setValue(60); row.addWidget(self.cap,1); self.cap_label=text('60%'); self.cap.valueChanged.connect(lambda n:self.cap_label.setText(f'{n}%')); row.addWidget(self.cap_label); l.addLayout(row)
        self.music_button=button('开启音乐随动',True); self.music_button.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed); self.music_button.clicked.connect(self.toggle_music); l.addWidget(self.music_button)
        row=QHBoxLayout(); self.remember_button=button('记住歌曲风格'); self.remember_button.clicked.connect(self.remember_track); row.addWidget(self.remember_button)
        self.forget_button=button('清除歌曲记忆'); self.forget_button.clicked.connect(self.forget_tracks); row.addWidget(self.forget_button)
        self.memory_count=text('已记忆 0 首歌曲','small'); row.addWidget(self.memory_count); row.addStretch(); l.addLayout(row)
        l.addWidget(text('手机直接播放时可选麦克风拾取环境声音，可能混入人声。自动变化并非精确踩拍。','small')); l.addStretch(); return w

    def screen_page(self):
        w=QWidget(); row=QBoxLayout(QBoxLayout.LeftToRight,w); self.screen_layout=row; row.setContentsMargins(0,0,0,0); row.setSpacing(14)
        hero=QFrame(); self.screen_hero=hero; hero.setObjectName('screenHero'); hero.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding); hl=QVBoxLayout(hero); hl.setContentsMargins(22,20,22,20); hl.addWidget(text('屏幕氛围预览','sectionTitle')); hl.addWidget(ScreenVisual(),1); hl.addWidget(text('示意画面 · 不是屏幕实时预览','small')); row.addWidget(hero,4)
        details=panel(); details.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding); row.addWidget(details,5); l=QVBoxLayout(details); l.setContentsMargins(24,22,24,22); l.setSpacing(14)
        l.addWidget(text('屏幕氛围控制','sectionTitle'))
        l.addWidget(text('为电影、游戏或桌面创造柔和的环境配色。开启后定期在本机读取主屏幕并提取平均色；不保存和上传画面。','small'))
        self.screen_status=text('未开启 · 点击下方按钮后才会读取屏幕','muted'); l.addWidget(self.screen_status)
        self.screen_capability_note=text('','small'); l.addWidget(self.screen_capability_note)
        self.screen_button=button('开启屏幕氛围',True); self.screen_button.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed); self.screen_button.clicked.connect(self.toggle_screen); l.addWidget(self.screen_button)
        l.addWidget(text('需要音响当前支持自定义颜色；受蓝牙响应和设备灯效限制，颜色变化不是画面级实时同步。亮度不超过 50%，且不高于音乐随动页的最高亮度设置。','small')); l.addStretch(); return w

    def workshop_page(self):
        w=panel(); l=QVBoxLayout(w); l.setContentsMargins(24,20,24,20); l.setSpacing(10)
        l.addWidget(text('灯光工坊','sectionTitle'))
        l.addWidget(text('挑选光影组合成一段作品，可保存、导入和导出分享。','small'))
        row=QHBoxLayout(); row.setSpacing(8)
        self.prompt=QLineEdit(); self.prompt.setPlaceholderText('描述灵感，例如：雨夜里柔和的蓝色'); row.addWidget(self.prompt,1)
        suggest=button('根据文字推荐'); suggest.setFixedWidth(132); suggest.clicked.connect(self.suggest); row.addWidget(suggest); l.addLayout(row)
        self.suggest_info=text('本地关键词推荐，不联网','small'); l.addWidget(self.suggest_info)
        # Editor in causal order: pick a template, tune it, then commit.
        editor=QHBoxLayout(); editor.setSpacing(16)
        form=QVBoxLayout(); form.setSpacing(10)
        row=QHBoxLayout(); row.setSpacing(8); row.addWidget(text('场景预设','muted'))
        self.scene_combo=QComboBox(); self.scene_combo.addItems(list(scenes.BUILTINS)); row.addWidget(self.scene_combo,1)
        self.preview_scene=button('试看效果'); self.preview_scene.setFixedWidth(104); self.preview_scene.clicked.connect(self.apply_selected); row.addWidget(self.preview_scene); form.addLayout(row)
        row=QHBoxLayout(); row.setSpacing(8)
        row.addWidget(text('模式','muted')); self.edit_mode=QComboBox()
        for key, name in [('ocean','海洋'),('aurora','极光'),('blossom','繁花'),('sunrise','日出'),('fireplace','壁炉'),('solid','纯色')]: self.edit_mode.addItem(name,key)
        row.addWidget(self.edit_mode,1)
        row.addWidget(text('亮度','muted')); self.edit_brightness=QSpinBox(); self.edit_brightness.setRange(0,100); self.edit_brightness.setSuffix('%'); row.addWidget(self.edit_brightness)
        row.addWidget(text('颜色','muted')); self.edit_color=button('选择颜色'); self.edit_color.clicked.connect(self.choose_color); row.addWidget(self.edit_color)
        row.addWidget(text('时长','muted')); self.duration=QSpinBox(); self.duration.setRange(2,3600); self.duration.setValue(12); self.duration.setSuffix(' 秒'); row.addWidget(self.duration)
        form.addLayout(row)
        row=QHBoxLayout(); row.addStretch(); add=button('+ 加入作品步骤',True); add.setFixedWidth(168); add.clicked.connect(self.add_step); row.addWidget(add); form.addLayout(row)
        editor.addLayout(form,1)
        preview_col=QVBoxLayout(); preview_col.setSpacing(4)
        self.workshop_preview=ColorPreview(); preview_col.addWidget(self.workshop_preview)
        self.workshop_preview_label=text('当前编辑预览','small'); preview_col.addWidget(self.workshop_preview_label,alignment=Qt.AlignHCenter)
        editor.addLayout(preview_col); l.addLayout(editor)
        self.scene_combo.currentTextChanged.connect(self.load_builtin)
        self.edit_mode.currentIndexChanged.connect(lambda *_: self._sync_preview())
        self.edit_brightness.valueChanged.connect(lambda *_: self._sync_preview())
        self.load_builtin(self.scene_combo.currentText())
        head=QHBoxLayout(); self.steps_title=text('作品步骤（0 步 · 总时长 0 秒）','keyValue'); self.steps_title.setWordWrap(False); head.addWidget(self.steps_title); head.addStretch()
        self.remove_step_button=button('移除选中'); self.remove_step_button.clicked.connect(self.remove_step); head.addWidget(self.remove_step_button)
        self.clear_steps_button=button('清空'); self.clear_steps_button.clicked.connect(self.clear_steps); head.addWidget(self.clear_steps_button); l.addLayout(head)
        self.step_list=QListWidget(); self.step_list.setMinimumHeight(84); self.step_list.setMaximumHeight(120)
        self.steps_empty=text('还没有灯光步骤。在上方挑选预设或微调参数后，点击「+ 加入作品步骤」。','emptyHint')
        self.steps_empty.setAlignment(Qt.AlignCenter); self.steps_empty.setParent(self.step_list.viewport())
        self.step_list.currentRowChanged.connect(self._preview_step)
        l.addWidget(self.step_list)
        row=QHBoxLayout(); row.setSpacing(8); self.work_name=QLineEdit(); self.work_name.setPlaceholderText('给作品起个名字'); row.addWidget(self.work_name,1)
        self.save_work_button=button('保存作品'); self.save_work_button.clicked.connect(self.save_work); row.addWidget(self.save_work_button)
        imp=button('导入作品'); imp.clicked.connect(self.import_work); row.addWidget(imp)
        self.export_draft_button=button('导出作品'); self.export_draft_button.clicked.connect(self.export_draft); row.addWidget(self.export_draft_button)
        self.play_draft_button=button('播放作品',True); self.play_draft_button.clicked.connect(self.play_draft); row.addWidget(self.play_draft_button); l.addLayout(row)
        self.work_name.textChanged.connect(lambda *_: self.refresh_workshop_state())
        l.addWidget(text('每个步骤会应用一次灯光设置；设备不支持某种颜色时会保留原色。','small')); l.addStretch()
        self.refresh_workshop_state(); return w

    def automation_page(self):
        w=panel(); l=QVBoxLayout(w); l.setContentsMargins(24,22,24,22); l.setSpacing(11)
        l.addWidget(text('场景与计划','sectionTitle'))
        self.work_combo=QComboBox(); l.addWidget(self.work_combo)
        row=QHBoxLayout(); self.play_saved_button=button('播放所选作品',True); self.play_saved_button.clicked.connect(self.play_saved); row.addWidget(self.play_saved_button); stop=button('停止自动控制'); stop.clicked.connect(self.stop_all); row.addWidget(stop); delete=button('删除作品'); delete.clicked.connect(self.delete_work); row.addWidget(delete); row.addStretch(); l.addLayout(row)
        row=QHBoxLayout(); imp=button('导入作品'); imp.clicked.connect(self.import_work); row.addWidget(imp); exp=button('导出作品'); exp.clicked.connect(self.export_work); row.addWidget(exp); refresh=button('刷新作品'); refresh.clicked.connect(self.reload_works); row.addWidget(refresh); row.addStretch(); l.addLayout(row)
        l.addSpacing(8); l.addWidget(text('每日计划','sectionTitle'))
        row=QHBoxLayout(); row.addWidget(text('每天', 'muted')); self.time=QTimeEdit(QTime(21,0)); self.time.setDisplayFormat('HH:mm'); row.addWidget(self.time); self.schedule=QCheckBox('启用所选作品'); row.addWidget(self.schedule); row.addStretch(); l.addLayout(row)
        self.schedule_note=text('计划仅在应用运行、音响已连接且已启用时生效；关闭应用后停止。','small'); l.addWidget(self.schedule_note)
        l.addSpacing(8); l.addWidget(text('与 Codex 一起创作','sectionTitle'))
        l.addWidget(text('Codex 可通过 MCP 控制状态灯。下方可以手动预览；目前不会自动订阅 Codex 通知。','small'))
        row=QHBoxLayout(); self.agent_state=QComboBox()
        for title,key in [('工作中','working'),('等待操作','waiting'),('已完成','done'),('遇到错误','error')]: self.agent_state.addItem(title,key)
        row.addWidget(self.agent_state,1); self.agent_preview=button('预览状态灯'); self.agent_preview.clicked.connect(self.preview_agent_state); row.addWidget(self.agent_preview); l.addLayout(row)
        self.operation=text('等待你的灵感','muted'); l.addWidget(self.operation); l.addStretch(); return w

    def preview_agent_state(self):
        key=self.agent_state.currentData(); self.send_scene({**scenes.BUILTINS[scenes.AGENT_STATES[key]],'enabled':True})

    def set_connected(self,connected):
        self.connected=connected
        for control in (self.music_button,self.screen_button,self.preview_scene,self.play_draft_button,self.play_saved_button,self.agent_preview): control.setEnabled(connected)
        self.restore_button.setEnabled(connected and self.snapshot is not None)
        self.refresh_workshop_state(); self.refresh_memory_state()
        if not connected:
            self.stop_all(); self.music_status.setText('连接音响后即可开启音乐随动'); self.screen_status.setText('连接音响后即可开启屏幕氛围')
        else:
            if self.music_status.text().startswith('连接音响后'): self.music_status.setText('选择声音来源后开启')
            if self.screen_status.text().startswith('连接音响后'): self.screen_status.setText('开启后读取主屏幕颜色')

    def update_light(self,state): self.current_scene=state; self.music_art.set_lighting(state)

    def scene_result(self,result):
        note='；'.join(result.get('warnings',[]))
        self.capability_note.setText(note); self.screen_capability_note.setText(note)
        self.operation.setText(note or '场景已应用并由音响确认')
        if self.play_steps and self.step_pending is not None:
            self.deadline=time.monotonic()+self.step_pending; self.step_pending=None

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'steps_empty') and self.steps_empty.isVisible():
            self.steps_empty.setGeometry(self.step_list.viewport().rect())
        if hasattr(self,'music_layout'):
            compact=self.width()<760
            if compact!=self.compact:
                reverse_pair(self.music_layout); reverse_pair(self.screen_layout); self.compact=compact
            self.music_layout.setDirection(QBoxLayout.TopToBottom if compact else QBoxLayout.LeftToRight)
            self.music_hero.setMaximumHeight(260 if compact else 16777215)
            self.screen_layout.setDirection(QBoxLayout.TopToBottom if compact else QBoxLayout.LeftToRight)
            self.screen_hero.setMaximumHeight(280 if compact else 16777215)

    def start_music(self):
        if self.running: return
        if not self.connected: self.music_status.setText('请先连接音响'); return
        self.capture_snapshot(); self.stop_all(); self.media_data=None; self.running=True; self.music_button.setText('停止音乐随动')
        source='microphone' if self.source.currentIndex()==1 else 'output'
        try:
            self.audio=music.AudioMonitor(self.audio_event.emit,self.error_event.emit,source); self.media=music.MediaMonitor(self.media_event.emit)
            self.source.setEnabled(False); self.audio.start(); self.media.start()
        except Exception as exc:
            self.stop_all(); self.music_status.setText('无法开启音乐随动：'+str(exc)); return
        self.music_status.setText(('正在使用麦克风' if source=='microphone' else '正在分析电脑输出')+' · 本机处理')

    def toggle_music(self):
        if self.running: self.stop_all()
        else: self.start_music()

    def toggle_screen(self):
        if self.screen_running: self.stop_all(); return
        if not self.connected: self.screen_status.setText('请先连接音响'); return
        self.capture_snapshot(); self.stop_all(); self.screen_running=True; self.screen_button.setText('停止屏幕氛围'); self.screen_status.setText('正在本机读取主屏幕配色')

    def stop_all(self):
        was_active=self.running or self.screen_running or bool(self.play_steps)
        self.running=False; self.screen_running=False; self.play_steps=[]; self.step_pending=None; self.last_scene=None
        if self.audio: self.audio.stop(); self.audio=None
        if self.media: self.media.stop(); self.media=None
        self.source.setEnabled(True)
        self.refresh_memory_state()
        self.music_button.setText('开启音乐随动'); self.music_status.setText('已停止 · 声音分析已关闭')
        if was_active: self.operation.setText('自动控制已停止')
        self.screen_button.setText('开启屏幕氛围'); self.screen_status.setText('已停止 · 不再读取屏幕')

    def on_audio(self,data):
        if not self.running: return
        self.energy=self.energy*.7+data['level']*.3
        self.bass=self.bass*.7+data['bass']*.3; self.high=self.high*.7+data['high']*.3
        self.bpm=data.get('bpm')
        source='麦克风使用中' if self.source.currentIndex()==1 else '电脑输出分析中'
        self.music_status.setText(f'{source} · 能量 {round(self.energy*100)}% · 低频 {round(self.bass*100)}%'+(f' · 约 {self.bpm} BPM' if self.bpm else ''))

    def on_media(self,data):
        if not self.running: return
        previous=self.media_data; self.media_data=data
        self.track.setText((data.get('title') or '正在播放') + ('  ·  '+data['artist'] if data.get('artist') else '') if data else '未检测到正在播放的曲目')
        self.track_hint.setText('已读取播放信息' if data and data.get('title') else '开始播放音乐并开启随动后将在此显示')
        self.refresh_memory_state()
        if data and data.get('title') and (not previous or (data['title'],data.get('artist'))!=(previous.get('title'),previous.get('artist'))):
            try:
                prefs=scenes.load_preferences(); style=prefs['songs'].get((data['title']+'\u0000'+data.get('artist','')).casefold())
                if style is not None: self.music_style.setCurrentIndex(style); self.music_status.setText('已应用这首歌保存的风格')
            except ValueError as exc: self.music_status.setText(str(exc))

    def refresh_memory_state(self):
        if not hasattr(self,'remember_button'): return
        try: count=len(scenes.load_preferences()['songs'])
        except ValueError: count=0
        self.memory_count.setText(f'已记忆 {count} 首歌曲')
        has_track=bool(self.running and self.media_data and self.media_data.get('title'))
        self.remember_button.setEnabled(has_track)
        self.forget_button.setEnabled(count>0)

    def remember_track(self):
        if not self.media_data or not self.media_data.get('title'): self.music_status.setText('请先开启音乐随动并播放可读取信息的歌曲'); return
        try:
            scenes.remember_song(self.media_data['title'],self.media_data.get('artist',''),self.music_style.currentIndex()); self.music_status.setText('已在本机记住这首歌的风格'); self.refresh_memory_state()
        except (ValueError,OSError) as exc: self.music_status.setText(str(exc))

    def forget_tracks(self):
        if QMessageBox.question(self,'清除歌曲记忆','确定清除本机保存的所有歌曲风格记忆吗？')!=QMessageBox.Yes: return
        try: scenes.clear_song_preferences(); self.music_status.setText('本机歌曲风格记忆已清除'); self.refresh_memory_state()
        except (ValueError,OSError) as exc: self.music_status.setText(str(exc))

    def restore_settings(self):
        try: cap=int(self.settings.value('brightness_cap',60))
        except (TypeError,ValueError): cap=60
        self.cap.setValue(max(10,min(100,cap)))
        try: style=int(self.settings.value('music_style',0))
        except (TypeError,ValueError): style=0
        self.music_style.setCurrentIndex(max(0,min(self.music_style.count()-1,style)))
        saved_time=QTime.fromString(str(self.settings.value('schedule_time','21:00')),'HH:mm')
        if saved_time.isValid(): self.time.setTime(saved_time)
        work_name=str(self.settings.value('schedule_work',''))
        if work_name:
            index=self.work_combo.findText(work_name)
            if index>0: self.work_combo.setCurrentIndex(index)
        # A plan whose work no longer exists must not look enabled.
        self.schedule.setChecked(str(self.settings.value('schedule_enabled','false')).lower()=='true'
                                 and self.work_combo.currentData() is not None)
        self.cap.valueChanged.connect(self.save_settings); self.music_style.currentIndexChanged.connect(self.save_settings)
        self.time.timeChanged.connect(self.save_settings); self.work_combo.currentIndexChanged.connect(self.save_settings); self.schedule.toggled.connect(self.save_settings)

    def save_settings(self,*_):
        self.settings.setValue('brightness_cap',self.cap.value()); self.settings.setValue('music_style',self.music_style.currentIndex())
        self.settings.setValue('schedule_time',self.time.time().toString('HH:mm')); self.settings.setValue('schedule_work',self.work_combo.currentText() if self.work_combo.currentData() else '')
        self.settings.setValue('schedule_enabled',self.schedule.isChecked())

    def on_error(self,message):
        if self.running: self.stop_all(); self.music_status.setText('无法分析所选声音来源：'+message)

    def send_scene(self,scene,automatic=False):
        if not self.connected: self.operation.setText('请先连接音响'); return
        if not automatic: self.stop_all()
        scene=scenes.validate(scene)
        self.apply.emit(scene); self.last_action=time.monotonic(); self.last_scene=scene

    def capture_snapshot(self):
        # Switching between automatic modes keeps the state from before
        # the first one; recapturing mid-mode would save its own output.
        if (self.running or self.screen_running or self.play_steps) and self.snapshot is not None:
            return
        state=self.current_scene
        if not state:
            self.snapshot=None; self.restore_button.setEnabled(False); return
        mode=next((name for name,number in scenes.MODES.items() if number==state.pattern),None)
        result={'brightness':state.brightness,'dynamics':state.dynamics,'area':state.element,'enabled':state.enabled}
        if mode: result['mode']=mode
        color=state.colors.get(state.pattern,())
        if len(color)==4 and color[0]==0xc0: result['color']='#%02x%02x%02x'%tuple(color[1:])
        self.snapshot=scenes.validate(result)
        self.restore_button.setEnabled(self.connected)

    def restore_light(self):
        if not self.snapshot: self.operation.setText('没有可恢复的灯光记录'); return
        if not self.connected: self.operation.setText('请先连接音响'); return
        self.send_scene(dict(self.snapshot))

    def tick(self):
        now=time.monotonic()
        if self.running and not self.busy and now-self.last_action>=6:
            key=['暖金时刻','深海律动','极光梦境'][self.music_style.currentIndex()]
            scene=dict(scenes.BUILTINS[key]); scene['enabled']=True
            scene['brightness']=min(self.cap.value(),max(10,round(16+self.energy*60)))
            scene['dynamics']=1 if self.energy<.28 and (not self.bpm or self.bpm<130) else 2
            if self.bass>.45: scene['color']=['#e99969','#3973b2','#a864bf'][self.music_style.currentIndex()]
            elif self.high>.35: scene['color']=['#e9d5a7','#63a9d0','#a69bdf'][self.music_style.currentIndex()]
            # Avoid repeated writes for unchanged or nearly unchanged output.
            if self.energy>.015 and (not self.last_scene or abs(scene['brightness']-self.last_scene.get('brightness',-99))>=4 or scene['mode']!=self.last_scene.get('mode') or scene['dynamics']!=self.last_scene.get('dynamics') or scene['color']!=self.last_scene.get('color')):
                self.send_scene(scene,True)
        if self.screen_running and not self.busy and now-self.last_action>=6:
            state=self.current_scene
            candidates=[state.pattern] + [17,16,18,19,20,21] if state else []
            supported=next((p for p in candidates if p in state.pattern_brightness and len(state.colors.get(p,()))==4 and state.colors[p][0]==0xc0),None) if state else None
            mode=next((name for name,pattern in scenes.MODES.items() if pattern==supported),None)
            if mode is None:
                self.stop_all(); self.screen_status.setText('设备未报告支持自定义颜色的灯效'); return
            screen=QGuiApplication.primaryScreen()
            if not screen: self.stop_all(); self.screen_status.setText('未找到主屏幕'); return
            image=screen.grabWindow(0).toImage().scaled(24,24,Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
            if image.isNull(): self.stop_all(); self.screen_status.setText('无法读取屏幕'); return
            pixels=[image.pixelColor(x,y) for y in range(image.height()) for x in range(image.width())]
            if pixels:
                color=QColor(*(round(sum(getattr(p,channel)() for p in pixels)/len(pixels)) for channel in ('red','green','blue')))
                scene={'mode':mode,'color':color.name(),'brightness':min(self.cap.value(),50),'dynamics':1,'enabled':True}
                self.screen_status.setText('本机屏幕取色 · '+color.name())
                if scene!=self.last_scene: self.send_scene(scene,True)
        if self.play_steps and not self.busy and now>=self.deadline:
            if self.play_index>=len(self.play_steps):
                self.play_steps=[]; self.operation.setText('作品播放完成'); return
            step=self.play_steps[self.play_index]; self.play_index+=1
            self.step_pending=step['seconds']; self.deadline=float('inf'); self.send_scene(step['scene'],True); self.operation.setText(f'播放作品 · {self.play_index}/{len(self.play_steps)}')
        current=datetime.now(); day=current.strftime('%Y-%m-%d')
        if self.schedule.isChecked() and self.connected and self.work_combo.currentData() and current.hour==self.time.time().hour() and current.minute==self.time.time().minute() and self.last_day!=day:
            self.last_day=day; self.play_saved()

    def _sync_preview(self):
        if hasattr(self,'workshop_preview') and hasattr(self,'color'):
            self.workshop_preview.set_preview(self.color,self.edit_brightness.value())
            self.workshop_preview_label.setText(f'{self.edit_mode.currentText()} · {self.color} · {self.edit_brightness.value()}%')

    def _preview_step(self,row):
        if 0<=row<len(self.steps):
            scene=self.steps[row]['scene']
            self.workshop_preview.set_preview(scene.get('color','#466fa8'),scene.get('brightness',50))
            self.workshop_preview_label.setText(f'第 {row+1} 步预览')
        self.refresh_workshop_state()

    def refresh_workshop_state(self):
        if not hasattr(self,'step_list'): return
        count=len(self.steps); total=sum(step['seconds'] for step in self.steps)
        self.steps_title.setText(f'作品步骤（{count} 步 · 总时长 {total} 秒）')
        has_steps=count>0; has_selection=0<=self.step_list.currentRow()<count
        self.remove_step_button.setEnabled(has_selection)
        self.clear_steps_button.setEnabled(has_steps)
        named=bool(self.work_name.text().strip())
        self.save_work_button.setEnabled(has_steps and named)
        self.export_draft_button.setEnabled(has_steps and named)
        self.play_draft_button.setEnabled(has_steps and self.connected)
        self.steps_empty.setVisible(not has_steps)
        if not has_steps:
            self.steps_empty.setGeometry(self.step_list.viewport().rect())

    def suggest(self):
        name,scene=scenes.suggest(self.prompt.text()); self.scene_combo.setCurrentText(name); self.load_builtin(name); self.suggest_info.setText('本地推荐：'+name)

    def _show_edit_color(self):
        self.edit_color.setIcon(color_icon(self.color))
        self.edit_color.setText(f'颜色 {self.color}')
        self._sync_preview()
    def load_builtin(self,name):
        scene=scenes.BUILTINS[name]; self.edit_mode.setCurrentIndex(self.edit_mode.findData(scene['mode'])); self.edit_brightness.setValue(scene['brightness']); self.color=scene['color']; self._show_edit_color(); self._sync_preview()
    def choose_color(self):
        chosen=QColorDialog.getColor(QColor(self.color),self,'选择场景颜色')
        if chosen.isValid(): self.color=chosen.name(); self._show_edit_color()
    def selected_scene(self):
        return {'mode':self.edit_mode.currentData(),'color':self.color,'brightness':self.edit_brightness.value(),'dynamics':scenes.BUILTINS[self.scene_combo.currentText()]['dynamics'],'enabled':True}
    def apply_selected(self): self.send_scene(self.selected_scene())
    def add_step(self):
        if len(self.steps)>=24: self.operation.setText('一个作品最多 24 个步骤'); return
        duration=self.duration.value(); self.steps.append({'seconds':duration,'scene':self.selected_scene()}); self.step_list.addItem(f'{len(self.steps):02d}  ·  {self.edit_mode.currentText()}  ·  {self.color}  ·  {duration} 秒'); self.step_list.setCurrentRow(len(self.steps)-1); self.refresh_workshop_state()
    def remove_step(self):
        index=self.step_list.currentRow()
        if 0<=index<len(self.steps):
            self.steps.pop(index); self.step_list.takeItem(index)
            for row in range(self.step_list.count()):
                item=self.step_list.item(row)
                item.setText(re.sub(r'^\d+',f'{row+1:02d}',item.text()))
            self.refresh_workshop_state()
    def clear_steps(self): self.steps=[]; self.step_list.clear(); self.refresh_workshop_state(); self._sync_preview()
    def save_work(self):
        try:
            work=scenes.validate_work({'name':self.work_name.text(),'steps':self.steps}); works=scenes.load()
            if any(w['name'].casefold()==work['name'].casefold() for w in works): raise ValueError('已有同名作品')
            scenes.store(works+[work]); self.reload_works(); self._select_work(work['name']); self.operation.setText('作品已保存到本机')
        except (ValueError,OSError) as exc: QMessageBox.warning(self,'无法保存作品',str(exc))
    def reload_works(self):
        try: works=scenes.load()
        except ValueError as exc: self.operation.setText(str(exc)); return
        previous=self.work_combo.currentText() if self.work_combo.currentData() else ''
        self.work_combo.blockSignals(True)
        self.work_combo.clear(); self.work_combo.addItem('选择一个已保存的作品',None)
        for work in works: self.work_combo.addItem(work['name'],work)
        if previous:
            index=self.work_combo.findText(previous)
            if index>=0: self.work_combo.setCurrentIndex(index)
        self.work_combo.blockSignals(False)
        if hasattr(self,'schedule') and self.schedule.isChecked() and not self.work_combo.currentData():
            self.schedule.setChecked(False)
    def play(self,steps):
        if not self.connected: self.operation.setText('请先连接音响'); return
        if not steps: self.operation.setText('请先添加场景'); return
        self.capture_snapshot(); self.stop_all(); self.play_steps=list(steps); self.play_index=0; self.deadline=0.; self.tick()
    def play_draft(self): self.play(self.steps)
    def play_saved(self):
        work=self.work_combo.currentData()
        if work: self.play(work['steps'])
        else: self.operation.setText('请先选择作品')
    def _select_work(self,name):
        index=self.work_combo.findText(name)
        if index>=0: self.work_combo.setCurrentIndex(index)
    def delete_work(self):
        work=self.work_combo.currentData()
        if not work: self.operation.setText('请先选择要删除的作品'); return
        if QMessageBox.question(self,'删除作品',f'确定删除“{work["name"]}”？')!=QMessageBox.Yes: return
        was_scheduled=self.schedule.isChecked()
        try:
            scenes.store([x for x in scenes.load() if x['name']!=work['name']]); self.reload_works()
            if was_scheduled:
                self.schedule.setChecked(False); self.operation.setText('作品已删除，每日计划已关闭')
            else:
                self.operation.setText('作品已删除')
        except (ValueError,OSError) as exc: QMessageBox.warning(self,'无法删除',str(exc))
    def export_work(self):
        work=self.work_combo.currentData()
        if not work: self.operation.setText('请先选择作品'); return
        path,_=QFileDialog.getSaveFileName(self,'导出灯光作品',work['name']+'.json','灯光作品 (*.json)')
        if path:
            try: Path(path).write_text(json.dumps({'version':1,'work':work},ensure_ascii=False,indent=2),encoding='utf-8')
            except OSError as exc: QMessageBox.warning(self,'无法导出',str(exc))
    def export_draft(self):
        try:
            work=scenes.validate_work({'name':self.work_name.text(),'steps':self.steps})
        except ValueError as exc:
            QMessageBox.warning(self,'无法导出',str(exc)); return
        path,_=QFileDialog.getSaveFileName(self,'导出灯光作品',work['name']+'.json','灯光作品 (*.json)')
        if path:
            try:
                Path(path).write_text(json.dumps({'version':1,'work':work},ensure_ascii=False,indent=2),encoding='utf-8')
                self.operation.setText('作品已导出')
            except OSError as exc: QMessageBox.warning(self,'无法导出',str(exc))

    def import_work(self):
        path,_=QFileDialog.getOpenFileName(self,'导入灯光作品','','灯光作品 (*.json)')
        if not path: return
        try:
            if Path(path).stat().st_size>100000: raise ValueError('文件过大')
            data=json.loads(Path(path).read_text(encoding='utf-8'))
            if data.get('version')!=1: raise ValueError('作品版本不支持')
            work=scenes.validate_work(data['work']); works=scenes.load()
            if any(x['name'].casefold()==work['name'].casefold() for x in works): raise ValueError('已有同名作品')
            scenes.store(works+[work]); self.reload_works(); self._select_work(work['name']); self.operation.setText('作品已导入')
        except (ValueError,OSError,KeyError,TypeError,AttributeError) as exc: QMessageBox.warning(self,'无法导入',str(exc))
