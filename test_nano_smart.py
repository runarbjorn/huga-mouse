from nano_smart import RelativeSmart, filter_move, interior, EDGE, ClickGuard
import unittest, random
screens=((-230,1440,2650,3240),(0,0,2560,1440))


class ClickAssistance(unittest.TestCase):
    def test_short_press(self):
        guard=ClickGuard()
        guard.button(0x201,1,150)
        self.assertTrue(guard.holds(1.14,(110,200),(115,202),screens))
        guard.button(0x202,1.145,150)
        self.assertFalse(guard.holds(1.146,(110,200),(115,202),screens))

    def test_right_click_never_holds(self):
        guard=ClickGuard()
        guard.button(0x204,1,150)
        self.assertFalse(guard.holds(1.01,(110,200),(115,202),screens))

    def test_hold_for_drag_and_missing_release(self):
        guard=ClickGuard()
        guard.button(0x201,1,250)
        self.assertFalse(guard.holds(1.25,(110,200),(111,201),screens))
        self.assertFalse(guard.holds(2,(110,200),(111,201),screens))

    def test_disabled_and_seam(self):
        guard=ClickGuard()
        guard.button(0x201,1,0)
        self.assertFalse(guard.holds(1,(200,300),(203,302),screens))
        guard.button(0x201,2,250)
        self.assertFalse(guard.holds(2.01,(200,1440),(200,1439),screens))
        self.assertFalse(guard.holds(2.02,(200,1439),(200,1437),screens))

class Displays(unittest.TestCase):
    def test_transition(self):
        # Windows handles every event that the filter returns False for.
        for x in (0,63,64,1300,2495,2496,2559):
            for speed in (1,3,15,80,180):
                for sign in (-1,1):
                    s=RelativeSmart()
                    p=(x,1440-sign*320)
                    for i in range(1400):
                        now=i*.008
                        raw=(x,p[1]+speed*sign)
                        accepted=s.accept(p,raw,screens,now)
                        if not interior(p,screens) or interior(p,screens)!=interior(raw,screens):
                            self.assertFalse(accepted)
                        prev=p
                        if not accepted:
                            p=raw
                        if i%2==0:
                            p=s.step(p,screens,30,now) or p
                        self.assertGreaterEqual((p[1]-prev[1])*sign,0)
                        if (p[1]-1440)*sign>220:
                            break
                    else:
                        self.fail((x,speed,sign,p))

    def test_full_seam(self):
        for x in range(-230,2650):
            for y,dy in ((1440,-1),(1439,1),(1503,-10),(1376,10)):
                s=RelativeSmart()
                self.assertFalse(s.accept((x,y),(x,y+dy),screens,1))
                self.assertIsNone(s.step((x,y),screens,30,1.02))

    def test_stale_target(self):
        s=RelativeSmart()
        self.assertTrue(s.accept((400,1530),(400,1510),screens,1))
        self.assertFalse(s.accept((400,1530),(400,1520),screens,1.01))
        self.assertIsNone(s.step((400,1530),screens,30,1.02))
        self.assertTrue(s.accept((400,1050),(400,1040),screens,1.2))
        self.assertIsNone(s.step((400,1800),screens,30,1.22))

    def test_bounds(self):
        rng=random.Random(0)
        s=RelativeSmart()
        p=(1500,1200)
        for i in range(30000):
            raw=(p[0]+rng.randint(-85,85),p[1]+rng.randint(-85,85))
            now=i*.015
            accepted=s.accept(p,raw,screens,now)
            # A zero-delta packet is passed through and does not cancel smoothing.
            if accepted or p==raw:
                destination=s.step(p,screens,30,now) or p
                self.assertIsNotNone(interior(p,screens))
                self.assertEqual(interior(destination,screens),interior(p,screens))
                p=destination
            else:
                self.assertIsNone(s.step(p,screens,30,now))
                p=raw if interior(raw,screens) else (1200,rng.choice((1200,1600)))

    def test_events(self):
        for m in range(0x201,0x20f):
            self.assertFalse(filter_move(m,0,0))
        self.assertFalse(filter_move(0x200,1,0))
        self.assertFalse(filter_move(0x200,0,0xff515780))
        self.assertTrue(filter_move(0x200,0,0))

    def test_steady_inside_both_monitors(self):
        for y in (720,2300):
            p=(600,y)
            s=RelativeSmart()
            for i in range(120):
                self.assertTrue(s.accept(p,(600+(1 if i%2==0 else -1),y),screens,i*.012))
                self.assertIsNone(s.step(p,screens,30,i*.012))
            self.assertFalse(s.accept(p,(600,y+300),screens,2))
            self.assertIsNone(s.step(p,screens,30,2.1))


if __name__=='__main__': unittest.main()
