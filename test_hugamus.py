import unittest
import queue
import time
import threading
import tempfile
from pathlib import Path
from unittest.mock import patch
from functools import reduce
from operator import xor
from motion import Controller, defaults, SmartAxis, SmartMotion
import profiles
import smartnav_usb as usb


class Mouse:
    bounds = 0,0,1920,1080
    def __init__(self):
        self.cursor = (900,500)
        self.events = []
        self.keys = set()

    def pos(self):
        return self.cursor

    def move(self,x,y):
        self.cursor = x,y
        return True

    def button(self,k,d):
        self.events.append((k,d))

    def scroll(self,s):
        self.events.append(s)

    def key(self,k):
        return k in self.keys


class LanguageTests(unittest.TestCase):
    def test_english_and_icelandic(self):
        import language
        with patch.object(language, 'ICELANDIC', False):
            self.assertEqual(language.tr('Huga Mouse'), 'Huga Mouse')
        with patch.object(language, 'ICELANDIC', True):
            self.assertEqual(language.tr('Huga Mouse'), 'HugaMús')
            self.assertEqual(language.tr('Movement'), 'Hreyfing')

    def test_translated_format_fields(self):
        import language
        import re
        for key, value in language.IS.items():
            self.assertEqual(re.findall('%[ds]', key), re.findall('%[ds]', value), key)


class Tests(unittest.TestCase):
    def setUp(self):
        self.m = Mouse()
        self.cfg = defaults()
        self.cfg.update(smooth=0,dead=0)
        self.c = Controller(self.m,self.cfg)
        self.frame(0)

    def frame(self,t,x=320,y=240,switch=12):
        return self.c.update(t,switch,[(x,y,50)])

    def test_direction(self):
        self.assertEqual(self.frame(.01,318,241),(922,511))

    def test_classic_curve(self):
        self.assertEqual(SmartAxis.process_noise(0,120),0)
        self.assertAlmostEqual(SmartAxis.process_noise(111,120),.01)
        self.assertAlmostEqual(SmartAxis.process_noise(55.5,120),.0004982526278,places=10)
        axis=SmartAxis(0)
        self.assertEqual(axis.step(222,120),111)
        self.assertAlmostEqual(axis.step(222,120),152.625)

    def test_classic_scaling(self):
        cfg=defaults()
        move=SmartMotion((320,240),(2560,1440))
        self.assertEqual(move.step((319,242),cfg,False),(22,33))
        self.assertEqual(move.step((319,242),cfg,False),(7,11))

    def test_classic_independent_axes(self):
        cfg=defaults()
        a,b=(SmartMotion((320,240),(2560,1440)) for _ in range(2))
        for i in range(100):
            self.assertEqual(a.step((320-i*.05,200),cfg,False)[0],b.step((320-i*.05,240),cfg,False)[0])

    def test_classic_relative_and_loss(self):
        self.m.logical_size=(2560,1440)
        self.m.relative=lambda x,y:self.m.move(self.m.pos()[0]+x,self.m.pos()[1]+y)
        self.c=Controller(self.m,dict(defaults(),classic=True),True)
        self.frame(0)
        self.assertEqual(self.frame(.01,319,242),(922,533))
        self.c.update(.02,12,[])
        self.frame(.03,200,100)
        self.assertEqual(self.m.pos(),(922,533))

    def start_input_without_window(self):
        from hugamus import App
        app=App.__new__(App)
        app.mouse=self.m
        app.device='usb'
        app.control=self.c
        app.input_lock=threading.RLock()
        app.last_data=app.epoch=time.monotonic()
        app.key_time=app.frames=0
        app.target=app.input_error=None
        app.trial=False
        stop=threading.Event()
        frames=queue.SimpleQueue()
        worker=threading.Thread(target=app.input_loop,args=(stop,frames),daemon=True)
        worker.start()
        def finish():
            stop.set()
            worker.join(1)
            self.assertFalse(worker.is_alive())
        self.addCleanup(finish)
        def send(state,x=320):
            frames.put((time.monotonic(),(state,[(x,240,50)])))
        return app,send,frames,worker

    def test_release_while_ui_blocked(self):
        app,send,frames,worker=self.start_input_without_window()
        released=threading.Event()
        def button(name,down):
            self.m.events.append((name,down))
            if not down:
                released.set()
        self.m.button=button
        send(12)
        send(4,318)
        send(12,318)
        self.assertTrue(released.wait(.75))
        self.assertEqual(self.m.events,[('left',True),('left',False)])
        self.assertEqual(self.m.pos(),(922,500))
        self.assertIsNone(app.input_error)

    def test_disconnect_releases_button_without_ui(self):
        app,send,frames,worker=self.start_input_without_window()
        send(12)
        send(8)
        frames.put((time.monotonic(),OSError('camera disconnected')))
        worker.join(1)
        self.assertIsInstance(app.input_error,OSError)
        self.assertEqual(self.m.events,[('right',True),('right',False)])

    def test_rotation(self):
        self.cfg['rotation']=90
        self.assertEqual(self.frame(.01,318,241),(889,522))

    def test_inversion(self):
        self.cfg.update(invert_x=True,invert_y=True)
        self.assertEqual(self.frame(.01,318,241),(878,489))

    def test_center(self):
        self.c.center()
        self.frame(.1,50)
        self.assertEqual(self.m.pos(),(960,540))

    def test_no_jump(self):
        self.c.update(.01,12,[])
        self.frame(.02,100)
        self.assertEqual(self.m.pos(),(900,500))
        self.frame(.03,320)
        self.assertEqual(self.m.pos(),(900,500))

    def test_override(self):
        self.m.move(200,400)
        self.frame(.01,317)
        self.frame(.09,312)
        self.assertEqual(self.m.pos(),(200,400))

    def test_abs(self):
        self.cfg['absolute']=True
        self.frame(.01,300)
        self.frame(.02,310)
        self.assertEqual(self.frame(.03),(900,500))

    def test_clicks(self):
        self.frame(.01,switch=4)
        self.frame(.02,switch=4)
        self.frame(.03)
        self.assertEqual(self.m.events,[('left',True),('left',False)])

    def test_release_click(self):
        self.cfg['release_click']=True
        self.frame(.01,switch=8)
        self.assertFalse(self.m.events)
        self.frame(.02)
        self.assertEqual(self.m.events,[('right',True),('right',False)])

    def test_drag_lost(self):
        self.c.action('drag',True,.01,'test')
        self.c.update(.02,12,[])
        self.assertEqual(self.m.events,[('left',True),('left',False)])

    def test_dwell(self):
        self.cfg.update(dwell=True,delay=500)
        for n in range(1,250):
            self.frame(n/100)
        self.assertEqual(self.m.events,[('left',True),('left',False)])

    def test_pause(self):
        self.c.keys(0)
        for key_down in [True,False,True,False]:
            self.m.keys={120} if key_down else set()
            self.c.keys(.01)
            if len(self.m.keys):
                self.frame(.02,318)
        self.assertFalse(self.c.paused)
        self.assertEqual(self.m.pos(),(900,500))

    def test_scroll(self):
        self.c.scroll=True
        self.frame(.01,y=247)
        self.assertEqual(self.m.events,[-2])

    def test_precision(self):
        self.c.precision=True
        self.frame(.01,319)
        self.assertLess(self.m.pos()[0],905)

    def test_noise(self):
        self.c.update(.01,12,[(300,238,1),(320,240,30),(180,25,400)])
        self.assertEqual(self.m.pos(),(900,500))

    def test_profile(self):
        with tempfile.TemporaryDirectory() as path,patch.object(profiles,'BASE',Path(path)),patch.object(profiles,'FILE',Path(path)/'test.json'):
            profiles.save('Mín',{'Mín':self.cfg})
            self.assertEqual(profiles.read(),('Mín',{'Mín':self.cfg}))

    def test_usb(self):
        data=bytearray([3,0,0,0,0,0,0,1,44,28,31,28,45,28,31,28])
        data[2]=reduce(xor,data[:8])^0xaa
        data.extend(len(data).to_bytes(4,'big'))
        self.assertEqual(usb.decode(data),(12,[(270.75,300.5,4)]))
        data[0]=1
        with self.assertRaises(ValueError):
            usb.decode(data)
        with self.assertRaises(ValueError):
            usb.decode(data[:-1])

    def test_usb_start(self):
        s=usb.Source.__new__(usb.Source)
        from types import SimpleNamespace
        from unittest.mock import Mock
        s.dev=SimpleNamespace(read=Mock(side_effect=TimeoutError))
        s.usb=SimpleNamespace(core=SimpleNamespace(USBTimeoutError=TimeoutError))
        packets=[]
        s.send=lambda *args:packets.append(bytes(args))
        s.request=lambda cmd,tag:bytes([7,tag,0,1,0,0,2])
        s.start(b'')
        self.assertEqual(packets[-1],b'\x14\x00')
        self.assertNotIn(b'\x1b',packets)


if __name__=='__main__':
    unittest.main()
