"""Visual language for the native Windows interface."""
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QComboBox, QSpinBox, QTimeEdit, QStackedWidget

STYLE = '''
QWidget { color:#1d1d1f; font-family:"Segoe UI Variable Text", "Microsoft YaHei UI", "Segoe UI"; font-size:13px; }
QMainWindow, QWidget#main { background:#f5f5f7; }
QWidget#sidebar { background:#ededf1; border-right:1px solid #dedee4; }
QLabel#brand { color:#1d1d1f; font-size:21px; font-weight:700; letter-spacing:3px; }
QLabel#brandSub { color:#8a8a95; font-size:9px; font-weight:600; letter-spacing:1.4px; }
QLabel#sideLabel { color:#8b8b96; font-size:11px; font-weight:600; }
QLabel#sidebarDevice { color:#31313a; font-size:12px; font-weight:600; }
QFrame#sidebarCard { background:#f8f8fa; border:1px solid #e2e2e8; border-radius:15px; }
QPushButton#nav { color:#61616d; text-align:left; padding:11px 13px; border:1px solid transparent; border-radius:10px; background:transparent; font-size:13px; font-weight:500; }
QPushButton#nav:checked { background:#ffffff; border:1px solid #e2e2e8; color:#1d1d1f; font-weight:600; }
QPushButton#nav:hover:!checked { background:#e4e5eb; color:#1d1d1f; }
QPushButton#nav:focus-visible, QPushButton:focus-visible { border:2px solid #70aaff; }
QLabel#eyebrow { color:#8a8a98; font-size:10px; font-weight:700; letter-spacing:1.4px; }
QLabel#title { color:#1d1d1f; font-size:28px; font-weight:700; letter-spacing:-0.3px; }
QLabel#subtitle { color:#81818d; font-size:12px; }
QLabel#sectionTitle { color:#202026; font-size:17px; font-weight:700; }
QLabel#muted { color:#777782; font-size:12px; }
QLabel#small { color:#9999a4; font-size:11px; }
QLabel#value { color:#27272f; font-size:16px; font-weight:600; }
QLabel#eqValue { color:#33333c; font-size:12px; font-weight:600; }
QLabel#bigValue { color:#22222a; font-size:28px; font-weight:600; }
QFrame#card { background:#ffffff; border:1px solid #e9e9ed; border-radius:20px; }
QFrame#hero { background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #edf1f9,stop:0.55 #e4e8f1,stop:1 #d9dcea); border:1px solid #e4e5ef; border-radius:22px; }
QFrame#studioHero { background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #eff1fb,stop:0.6 #e4e8f7,stop:1 #dddff1); border:1px solid #e4e5ef; border-radius:22px; }
QFrame#screenHero { background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #e8e9ff,stop:0.5 #eef5ff,stop:1 #faeaf0); border:1px solid #e5e7f1; border-radius:22px; }
QPushButton#primary { background:#1677ef; color:#ffffff; border:1px solid #1677ef; border-radius:10px; padding:10px 18px; font-weight:600; }
QPushButton#primary:hover { background:#0869df; border-color:#0869df; }
QPushButton#primary:pressed { background:#075dc5; }
QPushButton#primary:disabled { background:#dfe3e9; border-color:#dfe3e9; color:#a8aab0; }
QPushButton#outline { background:#f4f4f7; color:#3f404a; border:1px solid #e8e8ed; border-radius:10px; padding:9px 14px; font-weight:500; }
QPushButton#outline:hover { background:#ebebf1; border-color:#dcdce4; }
QPushButton#outline:pressed { background:#e3e5eb; }
QPushButton#outline:checked { background:#e8f1ff; border:1px solid #c7dcfc; color:#1665c4; font-weight:600; }
QPushButton#outline:disabled { color:#bdbdc5; background:#f5f5f7; border-color:#eeeeF1; }
QPushButton#pattern { text-align:left; background:#f7f7f9; color:#464650; border:1px solid #f0f0f3; border-radius:12px; padding:11px 12px; font-weight:500; }
QPushButton#pattern:hover { background:#f0f2f8; border-color:#dce3f2; }
QPushButton#pattern:checked { background:#edf4ff; color:#1464c5; border:1px solid #bbd5fb; font-weight:600; }
QPushButton#pattern:disabled { color:#c6c6ce; background:#f8f8fa; }
QComboBox { background:#f6f6f8; border:1px solid #e5e5eb; border-radius:9px; padding:9px 12px; color:#34343d; min-height:18px; }
QComboBox:hover { border:1px solid #ceced8; }
QComboBox:disabled { color:#bcbcc5; }
QComboBox::drop-down { border:0; width:28px; }
QComboBox::down-arrow { width:0; height:0; }
QComboBox QAbstractItemView { background:#ffffff; border:1px solid #dedee5; selection-background-color:#e9f2ff; selection-color:#1d1d1f; padding:5px; outline:0; }
QLineEdit, QSpinBox, QTimeEdit, QListWidget { background:#f7f7f9; border:1px solid #e7e7ec; border-radius:10px; padding:9px; color:#34343c; selection-background-color:#d2e5ff; }
QLineEdit:focus, QSpinBox:focus, QTimeEdit:focus { border:1px solid #8abaff; background:#ffffff; }
QSpinBox::up-button, QTimeEdit::up-button { subcontrol-origin:border; subcontrol-position:top right; width:25px; border:0; background:transparent; }
QSpinBox::down-button, QTimeEdit::down-button { subcontrol-origin:border; subcontrol-position:bottom right; width:25px; border:0; background:transparent; }
QSpinBox::up-arrow, QSpinBox::down-arrow, QTimeEdit::up-arrow, QTimeEdit::down-arrow { width:0; height:0; }
QListWidget::item { padding:7px; border-radius:6px; }
QListWidget::item:selected { color:#155eba; background:#e9f2ff; }
QTabWidget::pane { border:0; background:transparent; top:-1px; }
QTabBar::tab { background:transparent; color:#858591; padding:12px 17px; border-bottom:2px solid transparent; }
QTabBar::tab:hover { color:#363640; }
QTabBar::tab:selected { color:#1d1d1f; border-bottom:2px solid #1677ef; font-weight:600; }
QCheckBox { spacing:8px; color:#545460; }
QSlider::groove:horizontal { height:5px; background:#e4e5ea; border-radius:2px; }
QSlider::sub-page:horizontal { background:#2383f6; border-radius:2px; }
QSlider::handle:horizontal { background:#ffffff; border:1px solid #c9cbd2; width:17px; margin:-7px 0; border-radius:9px; }
QSlider:disabled::handle:horizontal { background:#e5e5e9; }
QSlider::groove:vertical { width:7px; background:#e9eaf0; border-radius:3px; }
QSlider::add-page:vertical { background:#7faaf1; border-radius:3px; }
QSlider::handle:vertical { background:#ffffff; border:1px solid #c4c9d3; height:16px; margin:0 -6px; border-radius:9px; }
QScrollBar:vertical { background:transparent; width:8px; margin:4px 1px; }
QScrollBar::handle:vertical { background:#ceced5; border-radius:3px; min-height:28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
'''

def navigation_icon(kind):
    """Small original vector icons, drawn on the fly at device scale."""
    pix=QPixmap(40,40); pix.fill(Qt.transparent)
    p=QPainter(pix); p.setRenderHint(QPainter.Antialiasing); p.scale(2,2)
    pen=QPen(QColor('#737e94'),1.45); pen.setCapStyle(Qt.RoundCap); pen.setJoinStyle(Qt.RoundJoin); p.setPen(pen); p.setBrush(Qt.NoBrush)
    if kind==0:
        p.drawEllipse(QRectF(6,4,8,8)); p.drawLine(10,1,10,2); p.drawLine(3,8,1,8); p.drawLine(17,8,19,8); p.drawLine(7,14,13,14); p.drawLine(8,17,12,17)
    elif kind==1:
        for x,top,bottom in ((4,6,15),(8,3,17),(12,5,15),(16,7,13)):
            p.drawLine(x,top,x,bottom)
    elif kind==2:
        p.drawRoundedRect(QRectF(4,3,12,14),3,3); p.drawEllipse(QRectF(8,6,4,4)); p.drawLine(8,13,12,13)
    else:
        path=QPainterPath(); path.moveTo(10,2); path.lineTo(11.7,7.4); path.lineTo(17,9); path.lineTo(11.7,10.6); path.lineTo(10,16); path.lineTo(8.3,10.6); path.lineTo(3,9); path.lineTo(8.3,7.4); path.closeSubpath(); p.drawPath(path); p.drawLine(16,2,16,5); p.drawLine(14,3,18,3)
    p.end(); return QIcon(pix)

def color_icon(color):
    pix=QPixmap(32,32); pix.fill(Qt.transparent); p=QPainter(pix); p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen); p.setBrush(QColor(color)); p.drawEllipse(QRectF(5,5,22,22)); p.end(); return QIcon(pix)

def _chevron(p,x,y,up=False):
    sign=-1 if up else 1
    p.drawLine(QPointF(x-3,y-sign*1.5),QPointF(x,y+sign*1.5))
    p.drawLine(QPointF(x,y+sign*1.5),QPointF(x+3,y-sign*1.5))

class ComboBox(QComboBox):
    def paintEvent(self,event):
        super().paintEvent(event)
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setPen(QPen(QColor('#858592' if self.isEnabled() else '#c5c5cc'),1.4,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin)); _chevron(p,self.width()-15,self.height()/2)

class _SpinArrows:
    def paintEvent(self,event):
        super().paintEvent(event)
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setPen(QPen(QColor('#858592' if self.isEnabled() else '#c5c5cc'),1.2,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        _chevron(p,self.width()-13,self.height()*.34,True); _chevron(p,self.width()-13,self.height()*.68)

class SpinBox(_SpinArrows,QSpinBox): pass
class TimeEdit(_SpinArrows,QTimeEdit): pass

class AdaptiveStack(QStackedWidget):
    """Size a scrollable stack for the visible page, not the tallest hidden page."""
    def minimumSizeHint(self):
        current=self.currentWidget()
        return current.minimumSizeHint() if current else super().minimumSizeHint()
    def sizeHint(self):
        current=self.currentWidget()
        return current.sizeHint() if current else super().sizeHint()

def reverse_pair(layout):
    """Change a two-column layout order without recreating controls."""
    if layout.count()!=2: return
    first=layout.takeAt(0); second=layout.takeAt(0)
    layout.addItem(second); layout.addItem(first)
