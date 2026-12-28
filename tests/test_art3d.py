import os
import unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import Qt, QEvent, QPointF
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication
from art import SpeakerArt
from transport import Lighting

class SpeakerModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.model=SpeakerArt(); self.model.resize(360,400); self.model.show(); self.app.processEvents()
    def tearDown(self): self.model.close(); self.app.processEvents()
    def test_drag_rotates_projected_mesh(self):
        self.assertGreater(len(self.model.cone),100)
        before=self.model.project((1,0,0))[0]; yaw=self.model.yaw
        for typ,pos,button,buttons in [(QEvent.MouseButtonPress,QPointF(100,100),Qt.LeftButton,Qt.LeftButton),
                                       (QEvent.MouseMove,QPointF(160,100),Qt.NoButton,Qt.LeftButton),
                                       (QEvent.MouseButtonRelease,QPointF(160,100),Qt.LeftButton,Qt.NoButton)]:
            QApplication.sendEvent(self.model,QMouseEvent(typ,pos,pos,button,buttons,Qt.NoModifier))
        self.assertGreater(self.model.yaw,yaw)
        self.assertNotEqual(self.model.project((1,0,0))[0],before)
    def test_device_light_changes_render(self):
        off=Lighting(False,60,17,2,1,{17:60},{17:(192,40,130,240)})
        on=Lighting(True,60,17,2,1,{17:60},{17:(192,40,130,240)})
        self.model.set_lighting(off); self.app.processEvents(); dark_image=self.model.grab().toImage(); dark=bytes(dark_image.bits())
        self.model.set_lighting(on); self.app.processEvents(); lit_image=self.model.grab().toImage(); lit=bytes(lit_image.bits())
        self.assertNotEqual(dark,lit)
        self.assertTrue(self.model.timer.isActive())
        self.model.set_lighting(off); self.assertFalse(self.model.timer.isActive())
    def test_color_and_lighting_area_change_render(self):
        blue=Lighting(True,70,17,2,2,{17:70},{17:(192,30,110,240)})
        warm=Lighting(True,70,17,2,3,{17:70},{17:(192,240,90,20)})
        self.model.set_lighting(blue); self.app.processEvents(); a_image=self.model.grab().toImage(); a=bytes(a_image.bits())
        self.model.set_lighting(warm); self.app.processEvents(); b_image=self.model.grab().toImage(); b=bytes(b_image.bits())
        self.assertNotEqual(a,b)

if __name__=='__main__': unittest.main()
