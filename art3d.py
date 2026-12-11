"""Interactive, procedurally modelled Aura-style speaker and simulated light.

The inner structure is a surface-of-revolution mesh projected in software so
the desktop app does not require a particular GPU or external 3D assets.
It is an artistic approximation, not a measurement of the physical speaker.
"""
import math
import time
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF
from PySide6.QtGui import QColor, QPainter, QPen, QLinearGradient, QRadialGradient, QPainterPath, QFont, QPolygonF
from PySide6.QtWidgets import QWidget, QSizePolicy

PALETTES = {
    16: ('#65c9fa', '#3f77ce', '#a7e7ee'),
    17: ('#92ebbc', '#6d8ce9', '#e1c2ff'),
    18: ('#f6a9c1', '#e67f9c', '#fff1df'),
    19: ('#f7b67f', '#ed7a6f', '#ffe3a4'),
    20: ('#ffb35e', '#ee6d42', '#ffe2a1'),
    21: ('#cfc5f5', '#8f8ed4', '#ece5ff'),
}

def tint(value,alpha=255):
    result=QColor(value); result.setAlpha(max(0,min(255,int(alpha)))); return result

def surface(profile,segments=48):
    """Return quads (radius/height profile rotated around the vertical axis)."""
    faces=[]
    for band,((r0,z0),(r1,z1)) in enumerate(zip(profile,profile[1:])):
        for i in range(segments):
            a=2*math.pi*i/segments; b=2*math.pi*(i+1)/segments
            vertices=((r0*math.cos(a),r0*math.sin(a),z0),(r0*math.cos(b),r0*math.sin(b),z0),
                      (r1*math.cos(b),r1*math.sin(b),z1),(r1*math.cos(a),r1*math.sin(a),z1))
            faces.append((vertices,(a+b)/2,band/(len(profile)-2)))
    return faces

class SpeakerArt(QWidget):
    def __init__(self):
        super().__init__(); self.state=None; self.clock=time.monotonic(); self.yaw=-.32; self.drag_x=None
        self.setMinimumSize(170,150); self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        self.setCursor(Qt.OpenHandCursor); self.setToolTip('拖动旋转立体模型；灯光根据设备设置模拟')
        self.setAccessibleName('可旋转的音响立体预览，灯光效果为模拟')
        # Smooth flared body and a recessed circular lens at the summit.
        self.cone=surface([(1.00,.02),(.98,.05),(.92,.09),(.83,.15),(.73,.22),(.62,.30),(.52,.39),(.43,.47),(.34,.54),(.27,.58)],40)
        self.timer=QTimer(self); self.timer.setInterval(50); self.timer.timeout.connect(self.animate)

    def set_lighting(self,state):
        self.state=state
        if self.isVisible() and state and state.enabled: self.timer.start()
        else: self.timer.stop()
        self.update()
    def animate(self):
        if self.isVisible() and self.state and self.state.enabled: self.update()
    def showEvent(self,event):
        super().showEvent(event)
        if self.state and self.state.enabled: self.timer.start()
    def hideEvent(self,event):
        self.timer.stop(); super().hideEvent(event)
    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton: self.drag_x=event.position().x(); self.setCursor(Qt.ClosedHandCursor); event.accept()
        else: super().mousePressEvent(event)
    def mouseMoveEvent(self,event):
        if self.drag_x is not None and event.buttons() & Qt.LeftButton:
            self.yaw+=(event.position().x()-self.drag_x)*.012; self.drag_x=event.position().x(); self.update(); event.accept()
        else: super().mouseMoveEvent(event)
    def mouseReleaseEvent(self,event):
        if event.button()==Qt.LeftButton: self.drag_x=None; self.setCursor(Qt.OpenHandCursor); event.accept()
        else: super().mouseReleaseEvent(event)

    def project(self,point):
        x,y,z=point; c=math.cos(self.yaw); s=math.sin(self.yaw)
        x,y=x*c-y*s,x*s+y*c
        return QPointF(x*132,55-z*137+y*31), y

    def draw_cone(self,p,primary,accent,level,phase):
        faces=[]; silhouette=QPainterPath(); silhouette.setFillRule(Qt.WindingFill)
        for vertices,angle,band in self.cone:
            projected=[self.project(v) for v in vertices]
            points=[q[0] for q in projected]
            # Give all projected polygons the same winding so their union can
            # act as a continuous mask for smooth reflected light.
            area=sum(points[i].x()*points[(i+1)%4].y()-points[(i+1)%4].x()*points[i].y() for i in range(4))
            if area<0: points.reverse()
            polygon=QPolygonF(points); silhouette.addPolygon(polygon)
            faces.append((sum(q[1] for q in projected)/4,polygon,angle,band))
        faces.sort(key=lambda face:face[0],reverse=True)
        p.setPen(Qt.NoPen)
        for _,polygon,angle,band in faces:
            # A moving, soft reflected band across a real revolved mesh.
            front=.35+.65*max(0,math.cos(angle+self.yaw+1.25))
            wave=.5+.5*math.sin(angle*1.6+phase*.8+band*2.8)
            mix=.22+.30*wave
            strength=level*(.68+.78*front)*(.68+.32*wave)*(1-.18*band)
            r=12+int(strength*((1-mix)*primary.red()+mix*accent.red()))
            g=15+int(strength*((1-mix)*primary.green()+mix*accent.green()))
            b=24+int(strength*((1-mix)*primary.blue()+mix*accent.blue()))
            shade=QColor(min(255,r),min(255,g),min(255,b))
            p.setPen(QPen(shade,.75,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin)); p.setBrush(shade); p.drawPolygon(polygon)
        if level>0:
            p.save(); p.setClipPath(silhouette)
            # Broad, moving light gradients soften facets without storing a
            # raster texture or sampling the user's actual environment.
            x=42*math.sin(self.yaw+phase*.25)
            light=QRadialGradient(x,9,125); light.setColorAt(0,tint(primary,155*level)); light.setColorAt(.45,tint(accent,65*level)); light.setColorAt(1,tint(primary,0))
            p.setPen(Qt.NoPen); p.setBrush(light); p.drawRect(QRectF(-145,-60,290,150))
            glint=QRadialGradient(-55*math.cos(self.yaw),24,80); glint.setColorAt(0,tint('#ffffff',65*level)); glint.setColorAt(1,tint(primary,0)); p.setBrush(glint); p.drawRect(QRectF(-145,-60,290,150))
            p.restore()

    def paintEvent(self,_):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setRenderHint(QPainter.SmoothPixmapTransform)
        scale=min(self.width()/390,self.height()/460); p.translate(self.width()/2,self.height()/2+17*scale); p.scale(scale,scale)
        state=self.state; on=bool(state and state.enabled); pattern=state.pattern if state else 16
        shades=PALETTES.get(pattern,PALETTES[16]); primary=QColor(shades[0]); accent=QColor(shades[1])
        if state:
            custom=state.colors.get(pattern,())
            if len(custom)==4 and custom[0]==0xc0: primary=QColor(*custom[1:])
        level=(state.brightness/100 if state else 0) if on else 0
        core=level if state and state.element in (1,2) else 0
        projected=level if state and state.element in (1,3) else 0
        speed={1:.45,2:.75,3:1.2}.get(state.dynamics if state else 2,.75)
        phase=(time.monotonic()-self.clock)*speed if pattern!=21 else 0
        pulse=.85+.15*math.sin(phase*1.15)

        # Ambient light and a contact shadow beneath the projected model.
        glow=QRadialGradient(0,15,210); glow.setColorAt(0,tint(primary,48*level)); glow.setColorAt(.5,tint(accent,20*level)); glow.setColorAt(1,tint(primary,0))
        p.setPen(Qt.NoPen); p.setBrush(glow); p.drawEllipse(QRectF(-210,-195,420,390))
        shadow=QRadialGradient(0,130,148); shadow.setColorAt(0,QColor(20,25,40,35)); shadow.setColorAt(1,QColor(20,25,40,0)); p.setBrush(shadow); p.drawEllipse(QRectF(-155,110,310,42))

        # The shell is a smoked, transparent enclosure. Its broad, flattened
        # crown and full-width inner structure follow the physical silhouette.
        dome=QPainterPath(); dome.moveTo(-139,50); dome.lineTo(-139,-36)
        dome.cubicTo(-139,-145,-122,-207,-75,-225); dome.cubicTo(-43,-238,43,-238,75,-225)
        dome.cubicTo(122,-207,139,-145,139,-36); dome.lineTo(139,50)
        dome.cubicTo(139,69,80,81,0,81); dome.cubicTo(-80,81,-139,69,-139,50); dome.closeSubpath()
        glass_back=QLinearGradient(-140,0,140,0)
        for pos,clr in [(0,QColor(36,39,48,116)),(.12,QColor(82,87,99,78)),(.47,QColor(113,120,132,42)),(.82,QColor(70,75,89,69)),(1,QColor(26,30,39,118))]: glass_back.setColorAt(pos,clr)
        p.setBrush(glass_back); p.setPen(QPen(QColor(62,68,78,125),1.3)); p.drawPath(dome)
        p.save(); p.setClipPath(dome)
        # Volcanic diffuser uses an actual 3D surface of revolution; mouse drag
        # rotates the sampled surface and the moving reflected light.
        self.draw_cone(p,primary,accent,core*pulse,phase)
        dome_glow=QRadialGradient(0,-26,130); dome_glow.setColorAt(0,tint(primary,48*core)); dome_glow.setColorAt(.45,tint(accent,27*core)); dome_glow.setColorAt(1,tint(primary,0)); p.setPen(Qt.NoPen); p.setBrush(dome_glow); p.drawEllipse(QRectF(-133,-122,266,210))

        # A glass sphere/lens at the centre of the diffuser, with a separate
        # optical reflection projected up into the canopy.
        lens,_=self.project((0,0,.59)); lx=lens.x(); ly=lens.y()
        halo=QRadialGradient(lx,ly-3,43); halo.setColorAt(0,tint('#ffffff',180*core)); halo.setColorAt(.20,tint(primary,145*core)); halo.setColorAt(1,tint(primary,0)); p.setBrush(halo); p.drawEllipse(QRectF(lx-44,ly-45,88,88))
        p.setBrush(QColor(13,19,29,220)); p.setPen(QPen(QColor(186,208,235,95),1)); p.drawEllipse(QRectF(lx-32,ly-9,64,20))
        lens_fill=QRadialGradient(lx-5,ly-7,23); lens_fill.setColorAt(0,tint('#ffffff',120+135*core)); lens_fill.setColorAt(.32,tint(primary,80+160*core)); lens_fill.setColorAt(1,QColor(40,56,75,210)); p.setBrush(lens_fill); p.setPen(QPen(QColor(209,228,244,130),.8)); p.drawEllipse(QRectF(lx-22,ly-16,44,29))
        p.setPen(Qt.NoPen); p.setBrush(QColor(255,255,255,140)); p.drawEllipse(QRectF(lx-12,ly-14,9,4))
        if projected:
            upper=QRadialGradient(0,-185,55); upper.setColorAt(0,tint('#ffffff',175*projected)); upper.setColorAt(.3,tint(primary,105*projected)); upper.setColorAt(1,tint(primary,0)); p.setBrush(upper); p.drawEllipse(QRectF(-56,-219,112,65))
            p.setBrush(tint(primary,120*projected)); p.drawEllipse(QRectF(-22,-188,44,13))
            p.setBrush(tint('#ffffff',110*projected)); p.drawEllipse(QRectF(-15,-188,30,8))
        # A subtle front reflection gives depth without hiding the interior.
        veil=QLinearGradient(-139,0,139,0); veil.setColorAt(0,QColor(18,22,30,75)); veil.setColorAt(.12,QColor(255,255,255,24)); veil.setColorAt(.4,QColor(255,255,255,4)); veil.setColorAt(.82,QColor(255,255,255,14)); veil.setColorAt(1,QColor(14,18,28,70)); p.setPen(Qt.NoPen); p.setBrush(veil); p.drawPath(dome)
        p.setPen(QPen(QColor(255,255,255,75),2)); p.setBrush(Qt.NoBrush); p.drawArc(QRectF(-129,-215,258,190),51*16,78*16)
        p.setPen(QPen(QColor(255,255,255,34),1.2)); p.drawArc(QRectF(-132,-209,264,208),186*16,39*16)
        p.restore()

        # Black upper control ring and softly rounded acoustic textile base.
        base=QPainterPath(); base.moveTo(-138,54); base.cubicTo(-142,69,-138,111,-123,126); base.cubicTo(-98,151,98,151,123,126); base.cubicTo(138,111,142,69,138,54); base.cubicTo(98,68,-98,68,-138,54); base.closeSubpath()
        fabric=QLinearGradient(0,50,0,150); fabric.setColorAt(0,QColor('#35363b')); fabric.setColorAt(.25,QColor('#24252a')); fabric.setColorAt(1,QColor('#111216'))
        p.setPen(QPen(QColor(15,17,21,230),1)); p.setBrush(fabric); p.drawPath(base)
        p.save(); p.setClipPath(base); p.setPen(QPen(QColor(195,200,208,22),.6))
        for x in range(-158,165,4): p.drawLine(x,56,x-32,149)
        p.setPen(QPen(QColor(0,0,0,23),.5))
        for x in range(-158,165,6): p.drawLine(x,149,x+32,56)
        p.restore()
        ring=QLinearGradient(0,42,0,78); ring.setColorAt(0,QColor('#111218')); ring.setColorAt(.45,QColor('#3c3e45')); ring.setColorAt(1,QColor('#17181e'))
        p.setBrush(ring); p.setPen(QPen(QColor(12,14,19,235),1)); p.drawEllipse(QRectF(-139,40,278,39))
        p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(217,225,238,45),.8)); p.drawArc(QRectF(-134,42,268,32),184*16,172*16)
        p.setPen(QColor(233,238,245,150)); p.setFont(QFont('Segoe UI',6)); p.drawText(QRectF(-78,35,156,16),Qt.AlignCenter,'harman / kardon')
        p.setPen(QColor(189,198,211,125)); p.setFont(QFont('Segoe UI',7)); p.drawText(QRectF(-90,56,180,13),Qt.AlignCenter,'ᛒ     ◇     ✦     −     +')
