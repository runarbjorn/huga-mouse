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
        self.cfg['assist']=False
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

    def test_locked_desktop_keeps_reader_and_discards_stale_presses(self):
        from motion import DesktopUnavailable
        locked=threading.Event()
        def unavailable():
            locked.set()
            raise DesktopUnavailable()
        self.m.resume_output=unavailable
        app,send,frames,worker=self.start_input_without_window()
        with app.input_lock:
            self.c.last_switch=12
            self.c.hold('sw2','left',True,0)
            self.m.pos=unavailable
        send(4)
        self.assertTrue(locked.wait(1))
        with app.input_lock:
            self.assertTrue(app.desktop_wait)
            self.assertFalse(self.c.held)
            self.assertIsNone(self.c.last_switch)
            self.m.pos=lambda:self.m.cursor
            self.m.resume_output=self.m.pos
        resumed=threading.Event()
        button=self.m.button
        def clicked(key,down):
            button(key,down)
            if key=='right' and not down:
                resumed.set()
        self.m.button=clicked
        for state in (4,12,8,12):
            send(state)
        self.assertTrue(resumed.wait(1))
        self.assertIsNone(app.input_error)
        self.assertTrue(worker.is_alive())
        self.assertEqual(self.m.events,[('left',True),('left',False),('right',True),('right',False)])

    def test_retry_delays_pause_and_cancellation(self):
        from hugamus import App
        from unittest.mock import Mock
        app=App.__new__(App)
        for key in ('root','start','try_button','info','note'):
            setattr(app,key,Mock())
        app.worker=app.target=app.retry_id=None
        app.closed=app.trial=app.return_to_vendor=app.resume_paused=False
        app.recover=True
        app.retry_delay=1
        app.control=self.c
        app.control.paused=True
        app.source=Mock()
        app.device='usb'
        app.begin=Mock()
        for ms in (1000,2000,4000,8000,15000,15000):
            app.failed(TimeoutError(),retry=True)
            self.assertTrue(app.resume_paused)
            app.root.after.assert_called_with(ms,app.reconnect)
            app.reconnect()
            app.begin.assert_called_with(retrying=True)
        app.failed(TimeoutError(),retry=True)
        app.stop()
        app.root.after_cancel.assert_called_once()
        app.begin.reset_mock()
        app.reconnect()
        app.begin.assert_not_called()

    def test_retry_yields_to_explicit_vendor_start(self):
        from hugamus import App,platform
        from unittest.mock import Mock
        app=App.__new__(App)
        app.closed=False
        app.source=None
        app.device='legacy'
        app.recover=True
        app.note=Mock()
        app.begin=Mock()
        with patch.object(platform,'vendor',return_value=[1],create=True):
            app.reconnect()
        self.assertFalse(app.recover)
        app.begin.assert_not_called()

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

    def test_guard_release_and_resume(self):
        self.frame(.01,318,switch=4)
        self.frame(.10,316,switch=4)
        self.frame(.12,315)
        self.frame(.21,314)
        self.frame(.29,313)
        self.assertEqual(self.m.pos(),(900,500))
        self.assertEqual(self.m.events,[('left',True),('left',False)])
        self.assertEqual(self.frame(.31,312),(911,500))

    def test_guard_tolerance_and_drag(self):
        for absolute in (True,False):
            self.setUp()
            self.cfg.update(absolute=absolute,speed_x=1)
            self.frame(.01,315,switch=4)
            self.frame(.11,310,switch=4)
            for i,x in enumerate((307,310,305,302)):
                self.frame(.17+i*.01,x,switch=4)
                self.assertEqual(self.m.pos(),(900,500))
            self.frame(.22,300,switch=4)
            self.assertEqual(self.m.pos(),(902,500))
            self.frame(.23,301,switch=4)
            self.assertEqual(self.m.pos(),(901,500))
            self.frame(.24,301)
            self.assertEqual(self.m.events,[('left',True),('left',False)])

    def test_guard_after_travel(self):
        for classic in (False,True):
            self.setUp()
            self.cfg.update(classic=classic,absolute=True,smooth=120)
            self.c.reset()
            self.frame(0)
            self.frame(.01,310)
            start=self.m.pos()
            self.assertNotEqual(start,(900,500))
            for t in (.02,.12,.18,.25):
                self.frame(t,308,switch=4)
                self.assertEqual(self.m.pos(),start)

    def test_smart_guard(self):
        for absolute in (True,False):
            self.setUp()
            self.cfg.update(classic=True,absolute=absolute,smooth=120)
            self.m.relative=lambda x,y:self.m.move(self.m.pos()[0]+x,self.m.pos()[1]+y)
            self.c.reset()
            self.frame(0)
            for t,x in ((.01,318),(.10,316),(.15,315),(.17,314.8),(.18,314.8)):
                self.frame(t,x,switch=4)
                self.assertEqual(self.m.pos(),(900,500))
            self.frame(.20,311,switch=4)
            self.assertGreater(self.m.pos()[0],900)
            self.c.update(.21,12,[])
            self.assertEqual(self.m.events,[('left',True),('left',False)])
            self.assertIsNone(self.c.guard_until)

    def test_no_guard_for_other_buttons_or_explicit_drag(self):
        self.frame(.01,319,switch=8)
        self.assertEqual(self.m.pos(),(911,500))
        self.frame(.02,319)
        self.c.action('drag',True,.3,'manual')
        self.frame(.3,319)
        self.frame(.31,318)
        self.assertEqual(self.m.pos(),(922,500))

    def test_zero_delays(self):
        self.cfg.update(press_ms=0,drag_px=0,after_ms=0)
        self.assertEqual(self.frame(.01,319,switch=4),(911,500))
        self.assertEqual(self.frame(.02,318),(922,500))

    def test_guard_profiles(self):
        old=profiles.clean({'assist':False})
        self.assertFalse(old['assist'])
        keys=('press_ms','drag_px','after_ms')
        self.assertEqual([old[k] for k in keys],[150,8,180])
        cfg=profiles.clean(dict(press_ms=501,drag_px=31,after_ms=501))
        self.assertEqual([cfg[k] for k in keys],[500,30,500])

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
            self.cfg.update(press_ms=70,drag_px=12,after_ms=20)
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
        self.assertEqual(packets[-2:],[b'\x14\x00', b'\x10\x20\x20'])
        self.assertNotIn(b'\x1b',packets)


if __name__=='__main__':
    unittest.main()
