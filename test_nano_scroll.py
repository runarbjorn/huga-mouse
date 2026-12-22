import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from nano_scroll import HoldScroll, ScrollOptions

class TestScroll(unittest.TestCase):
    def setUp(self):
        self.g=HoldScroll()
        self.g.begin(1.,ScrollOptions(enabled=True))

    def test_normal_tap(self):
        self.assertEqual(self.g.move(1.09,75,200),(0,0))
        self.assertTrue(self.g.finish(1.19))
        self.assertFalse(self.g.finish(1.2))

    def test_default_hold_time(self):
        self.assertEqual(self.g.move(1.1,0,20),(0,-1))
        self.assertFalse(self.g.finish(1.12))

    def test_directions_and_no_post_scroll_click(self):
        for vector,expected in [((20,1),(1,0)),((-20,1),(-1,0)),
                                ((1,20),(0,-1)),((1,-20),(0,1)),((20,20),(1,-1))]:
            self.assertEqual(self.g.move(1.21,*vector),expected)
        self.assertFalse(self.g.finish(1.5))
        self.assertEqual(self.g.move(1.6,40,40),(0,0))

    def test_threshold_and_reversal(self):
        self.g.begin(1,ScrollOptions(True,450,10,0,True,True))
        self.assertEqual(self.g.move(1.44,10,10),(0,0))
        self.assertEqual(self.g.move(1.46,9,9),(0,0))
        self.assertEqual(self.g.move(1.47,1,1),(-1,1))
        self.assertFalse(self.g.finish(1.49))

    def test_axis_limits(self):
        for mode,expected in [(1,(0,-1)),(2,(1,0))]:
            self.g.begin(0,ScrollOptions(True,200,5,mode))
            self.assertEqual(self.g.move(.3,20,20),expected)

    def test_cancel_and_recover(self):
        self.g.cancel()
        self.assertFalse(self.g.finish(1.3))
        self.assertFalse(self.g.begin(1,ScrollOptions()))
        self.assertTrue(self.g.begin(1,ScrollOptions(True)))
        self.assertTrue(self.g.expired(6))
        self.assertFalse(self.g.finish(7))
        self.assertTrue(self.g.begin(8,ScrollOptions(True)))
        self.assertTrue(self.g.finish(8.1))

    def test_persistence(self):
        with TemporaryDirectory() as d:
            cfg=ScrollOptions(True,340,8,1,True,False)
            cfg.save(Path(d))
            self.assertEqual(cfg,ScrollOptions.load(Path(d)))
            (Path(d)/'nano-scroll.json').write_text('{"enabled":true,"hold_ms":-2}')
            self.assertEqual(ScrollOptions.load(Path(d)),ScrollOptions())

@unittest.skipUnless(__import__('os').name=='nt','Windows hook routing')
class WindowsRoute(unittest.TestCase):
    def test_in_memory_hook(self):
        # Exercise the production hook with simulated events, a fake message
        # pump and a recording SendInput stub. No desktop input is generated.
        import nano_smart as ns
        import ctypes as c
        import threading
        from ctypes import wintypes as w
        from unittest.mock import Mock, patch
        from windows import RelativeInput
        for swap in (0,1):
            with self.subTest(swapped=swap):
                user=Mock()
                kernel=Mock()
                kernel.OpenProcess.return_value=1
                kernel.WaitForSingleObject.return_value=258
                user.SetThreadDpiAwarenessContext.return_value=1
                user.GetSystemMetrics.return_value=swap
                user.SetTimer.return_value=1
                user.CallNextHookEx.return_value=0
                user.EnumDisplayMonitors.side_effect=lambda dc,clip,visit,param:visit(None,None,c.pointer(w.RECT(0,0,1920,1080)),0)
                user.GetPhysicalCursorPos.side_effect=lambda p:c.memmove(p,c.byref(w.POINT(500,500)),c.sizeof(w.POINT))
                sent=[]
                def send(n,p,size):
                    event=c.cast(p,c.POINTER(RelativeInput)).contents
                    sent.append((event.flags,c.c_int32(event.data).value))
                    return 1
                user.SendInput.side_effect=send
                now=[0.]
                events=iter([(0.01,0x201),(0.02,0x202),(0.04,0x204),(.12,0x205),
                             (.22,0x204),(.30,0x200,30,0),(.33,0x200,20,0),
                             (.46,0x200,-20,0),(.49,0x200,0,20),(.51,0x200,0,-20),
                             (.54,0x205),(.56,0x204,0,0,1),(.58,0x205,0,0,1)])
                pending=[next(events)]
                routed=[]
                def pump(msg,*_):
                    if not pending[0]:
                        return 0
                    now[0]=round(now[0]+.01,2)
                    if now[0]>=pending[0][0]:
                        row=pending[0]+(0,0,0)
                        t,m,x,y,flags=row[:5]
                        event=(c.c_int32*8)(500+x,500+y,0,flags)
                        cb=user.SetWindowsHookExW.call_args.args[1]
                        routed.append(cb(0,m,c.addressof(event)))
                        pending[0]=next(events,None)
                    msg._obj.message=0x113
                    return 1
                user.GetMessageW.side_effect=pump
                with patch.object(ns.c,'WinDLL',side_effect=[user,kernel,Mock()]),patch.object(ns.time,'monotonic',side_effect=lambda:now[0]):
                    ns.run(123,[30,150,ScrollOptions(True)],threading.Event(),threading.Event())
                self.assertEqual(routed,[0,0]+[1]*9+[0,0])
                button=2 if swap else 8
                self.assertEqual(sent,[(button,0),(button*2,0),(4096,120),(4096,-120),(2048,-120),(2048,120)])
                user.SetPhysicalCursorPos.assert_not_called()
