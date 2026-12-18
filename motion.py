"""Shared, deterministic movement and click state. All times in monotonic seconds."""
from language import tr
from math import dist, exp, hypot, isfinite, sqrt, floor

ACTIONS = ('left', 'right', 'middle', 'double', 'drag', 'center', 'precision', 'scroll', 'pause', 'none')
KEYS = ('pause', 'center', 'scroll', 'precision', 'left', 'right', 'middle', 'double', 'drag')


class DesktopUnavailable(OSError):
    """The interactive desktop cannot currently accept pointer events."""


def defaults():
    return dict(classic=False, speed_x=11, speed_y=11, linked=True, smooth=120, invert_x=False, invert_y=False,
                pointer_assist=False, fine_gain=60, travel_gain=160, travel_speed=900,
                rotation=0, absolute=False, dead=6, accelerate=0, min_area=3, max_area=900,
                override=1000, typing=0, key_move=False, start_center=False, release_click=False,
                assist=True, press_ms=150, drag_px=8, after_ms=180,
                dwell=False, delay=950, radius=13, sound=False, ir=True, threshold=100,
                switch1='right', switch2='left', sticky1=False, sticky2=False, gravity=False,
                snap=200, stick=500, minimized=False, tray=True, hotkeys=[120,123,122,119,0,0,0,0,0],
                sticky=[True,False,False,False,False,False,False,False,False])


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


class SmartAxis:
    """Scalar equivalent of the SmartNAV 3.3 position estimator, in logical pixels."""
    def __init__(self, position):
        self.position = position
        self.variance = .1
        self.noise = 0.

    @staticmethod
    def process_noise(error, smoothing):
        # Regularized incomplete beta I_x(3,1/2) in closed form, with x clipped at 1.
        x = min(1., abs(error)/max(1., smoothing-9))
        q = .01 * (1 - sqrt(1-x)*(1 + .5*x + .375*x*x))
        return 0. if q < 1e-10 else q

    def step(self, target, smoothing):
        # Prediction precedes the adaptation, so Q affects the *next* sample.
        predicted = self.variance + self.noise
        error = target-self.position
        self.noise = self.process_noise(error, smoothing)
        gain = predicted/(predicted+.1)
        self.position += gain*error
        self.variance = (1-gain)*predicted
        return self.position


class SmartMotion:
    def __init__(self, raw, size):
        self.start = raw
        self.size = size
        self.axes = [SmartAxis(n/2) for n in size]
        self.previous = tuple(int(n/2) for n in size)

    def step(self, raw, c, precision):
        dx,dy = self.start[0]-raw[0],raw[1]-self.start[1]
        width,height = 640,480
        for _ in range(c['rotation']//90):
            dx,dy = -dy,dx
            width,height = height,width
        point = []
        for i,(delta,span,key) in enumerate(((dx,width,'x'),(dy,height,'y'))):
            speed = clamp(c['speed_'+key],1,20)
            scaled = delta*self.size[i]/span*speed*(-1 if c['invert_'+key] else 1)
            target = self.size[i]/2 + scaled
            if precision:
                target = floor(self.size[i]/2 + scaled*.25 + .5)
            point.append(int(self.axes[i].step(target,clamp(c['smooth'],10,120))))
        move = tuple(b-a for a,b in zip(self.previous,point))
        self.previous = tuple(point)
        return move


class PointerGain:
    """Scale observed desktop deltas. Never feed our last correction back as input."""
    def __init__(self):
        self.previous=None
        self.last=0.
        self.remainder=[0.,0.]

    def step(self,mouse,pos,t,cfg,precision):
        origin=self.previous
        dt=t-self.last
        self.previous,self.last=pos,t
        if origin is None or not .001<=dt<=.1 or dist(pos,origin)>180:
            self.remainder[:]=[0.,0.]
            return pos
        if pos==origin:
            return pos
        slow=clamp(cfg['fine_gain'],20,100)*.01
        fast=clamp(cfg['travel_gain'],100,300)*.01
        # Smooth transition from small corrections to traversing the display.
        ratio=dist(pos,origin)/dt/clamp(cfg['travel_speed'],300,2400)
        f=clamp((ratio-.22)/.78,0.,1.)
        gain=slow if precision else slow+(fast-slow)*f*f*(3-2*f)
        goal=[]
        for i in (0,1):
            delta=pos[i]-origin[i]
            lo=mouse.bounds[i]
            hi=lo+mouse.bounds[i+2]-1
            amount=delta*gain+self.remainder[i]
            pixels=round(amount)
            value=clamp(origin[i]+pixels,lo,hi)
            self.remainder[i]=0. if value in (lo,hi) else amount-pixels
            goal.append(value)
        goal=tuple(goal)
        # A newer HID report or another app may have moved the pointer meanwhile.
        if goal!=pos:
            observed=mouse.pos()
            if observed!=pos:
                # Leave new input for the next sample, but do not dwell at a stale position.
                self.remainder[:]=[0.,0.]
                return observed
            if mouse.move(*goal):
                # The OS may constrain movement to a window or nonrectangular display area.
                self.previous=mouse.pos()
                return self.previous
            self.remainder[:]=[0.,0.]
        return pos


class Controller:
    def __init__(self, mouse, cfg, test=False):
        self.mouse, self.cfg, self.test = mouse, cfg, test
        self.paused = self.precision = self.scroll = self.activated = False
        self.last = self.block = self.freeze = self.last_click = -100.
        self.held = {}
        self.active = {}
        self.previous_keys = None
        self.last_switch = None
        self.dwell_action = 'left'
        self.progress = 0
        self.reset()

    def reset(self):
        self.raw = self.expected = self.anchor = self.snap_at = None
        self.guard_until = None
        self.pointer_gain=None
        self.smart = None
        self.scroll_sum = self.progress = 0
        self.still = False

    def release(self):
        buttons=set(self.held.values()) - {None}
        self.held.clear()
        self.active.clear()
        self.reset()
        for key in buttons:
            self.mouse.button(key, False)

    def center(self):
        x, y, w, h = self.mouse.bounds
        self.mouse.move(x+w//2, y+h//2)
        self.reset()

    def click(self, key, t):
        if self.test or self.paused:
            return
        self.mouse.button(key, True)
        self.mouse.button(key, False)
        self.last_click = t
        if self.cfg['assist']:
            self.freeze = t+self.cfg["after_ms"]/1000

    def action(self, name, down, t, token, sticky=False):
        if self.test or name == 'none':
            return
        if sticky:
            if not down:
                return
            down = not self.active.get(token, False)
        self.active[token] = down
        if name in ('pause', 'precision', 'scroll'):
            state = not getattr(self, 'paused' if name == 'pause' else name) if sticky else down
            setattr(self, 'paused' if name == 'pause' else name, state)
            if name == 'pause' or state:
                self.release()
            self.reset()
        elif name == 'center':
            if self.cfg['key_move']:
                self.activated = down
                self.reset()
                if down and self.cfg['start_center']:
                    self.center()
            elif down:
                self.center()
        elif self.paused:
            return
        elif name == 'double' and down:
            self.click('left', t)
            self.click('left', t)
        elif name == 'drag':
            if down:
                self.hold('drag', 'left', 'drag' not in self.held, t)
        elif name in ('left', 'right', 'middle'):
            if self.cfg['release_click'] and not sticky:
                if down:
                    self.held[token] = None
                elif token in self.held:
                    self.held.pop(token)
                    self.click(name, t)
            else:
                self.hold(token, name, down, t, protect=not sticky)

    def hold(self, token, name, down, t, protect=False):
        if down and token not in self.held:
            if name not in self.held.values():
                self.mouse.button(name, True)
                c = self.cfg
                if protect and name == 'left' and c['assist'] and (c['press_ms'] or c['drag_px']):
                    self.guard_until = t+c['press_ms']/1000
                    self.guard_delta = (0, 0)
            self.held[token] = name
        elif not down and token in self.held:
            key = self.held.pop(token)
            if key and key not in self.held.values():
                self.mouse.button(key, False)
                if key == 'left' and self.guard_until is not None:
                    # Drop any pending movement even when the post-click delay is zero.
                    self.reset()
                if self.cfg['assist']:
                    self.freeze = t+self.cfg["after_ms"]/1000

    def guard_goal(self, pos, goal):
        dx,dy = goal[0]-pos[0], goal[1]-pos[1]
        if not self.guard_motion(dx,dy):
            return False
        # Discard blocked pixels at the source, preserving fractional movement.
        x,y = self.center_pos
        self.center_pos = x-dx, y-dy
        self.fx -= dx
        self.fy -= dy
        return True

    def guard_motion(self, dx, dy):
        # Use net displacement so back-and-forth tremor does not add up to a drag.
        x,y = self.guard_delta
        self.guard_delta = x+dx, y+dy
        if hypot(*self.guard_delta) <= self.cfg['drag_px']:
            return True
        self.guard_until = None
        return False

    def keys(self, t, pointer_only=False):
        c = self.cfg
        state = [bool(k and self.mouse.key(k)) for k in c['hotkeys']]
        if self.previous_keys is not None:
            for i, (old, down) in enumerate(zip(self.previous_keys, state)):
                enabled=not pointer_only or KEYS[i]=='pause' or (KEYS[i]=='precision' and c['pointer_assist'])
                if old != down and enabled:
                    self.action(KEYS[i], down, t, 'key%d'%i, c['sticky'][i])
        self.previous_keys = state
        if c['typing'] and any(self.mouse.key(k) for k in (*range(48,58), *range(65,91), 32, 8)):
            self.block = t+c['typing']/1000

    def switches(self, state, t):
        if self.last_switch is not None:
            for n, bit in (('1', 4), ('2', 8)):
                if (self.last_switch ^ state) & bit:
                    self.action(self.cfg['switch'+n], not (state & bit), t, 'sw'+n, self.cfg['sticky'+n])
        self.last_switch = state

    def dwell(self, pos, t):
        c = self.cfg
        self.progress = 0
        if self.test or not c['dwell'] or self.dwell_action == 'none' or self.scroll:
            self.anchor = None
            return
        if self.anchor is None or dist(self.anchor, pos) > c['radius']:
            self.still = False
            self.anchor, self.since = pos, t
        elif not self.still:
            self.progress = min(1, (t-self.since)*1000/c['delay'])
            if self.progress >= 1:
                self.still = True
                act = self.dwell_action
                if act == 'drag' or act == 'double':
                    self.action(act, True, t, 'dwell')
                else:
                    self.click(act, t)
                if 'drag' not in self.held:
                    self.dwell_action = 'left'
                if c['sound'] and hasattr(self.mouse, 'beep'):
                    self.mouse.beep()

    def observe_pointer(self,t):
        """Observe OS pointer reports, with optional gain and dwell actions."""
        if self.test or self.paused or t<self.block:
            self.pointer_gain=None
            self.anchor=None
            self.progress=0
            return
        pos=self.mouse.pos()
        if self.cfg['pointer_assist']:
            if self.pointer_gain is None:
                self.pointer_gain=PointerGain()
            pos=self.pointer_gain.step(self.mouse,pos,t,self.cfg,self.precision)
        else:
            self.pointer_gain=None
        self.dwell(pos,t)

    def update(self, t, switches, blobs):
        c, m = self.cfg, self.mouse
        if not self.test:
            self.switches(switches, t)
        dt = t-self.last
        self.last = t
        good = [b for b in blobs if c['min_area'] <= b[2] <= c['max_area']
                and all(isfinite(k) for k in b) and abs(b[0]) < 4096 and abs(b[1]) < 4096]
        if not good or self.paused or t < self.block or (c['key_move'] and not self.activated):
            if self.raw is not None and not good:
                self.release()
            self.reset()
            return
        pos = m.pos()
        if self.expected is not None and dist(pos, self.expected) > 2:
            self.block = t+c['override']/1000
            self.reset()
            return
        if self.raw is None or dt > .13:
            self.raw = self.filtered = self.origin = max(good, key=lambda b: b[2])[:2]
            self.expected = self.center_pos = pos
            self.fx, self.fy = pos
            if c['classic']:
                self.smart = SmartMotion(self.raw, getattr(m,'logical_size',m.bounds[2:]))
            return
        raw = min((b[:2] for b in good), key=lambda p: dist(p,self.raw))
        if dist(raw,self.raw) > 50:
            self.release()
            return
        self.raw = raw
        if self.guard_until is not None and not c['assist']:
            self.guard_until = None
        pressing = self.guard_until is not None and t < self.guard_until
        if self.guard_until is not None and not pressing and not c['drag_px']:
            self.guard_until = None
        if self.smart and not self.scroll:
            if t < self.freeze or pressing:
                if self.guard_until is not None:
                    self.center_pos = pos
                self.smart = SmartMotion(raw,self.smart.size)
                return
            dx,dy = self.smart.step(raw,c,self.precision)
            if not c['absolute'] and hasattr(m,'relative'):
                if self.guard_until is not None and self.guard_motion(dx,dy):
                    return
                if dx or dy:
                    if not m.relative(dx,dy):
                        self.reset()
                        raise OSError(tr('The system did not accept the movement'))
                    self.expected = m.pos()
                self.dwell(self.expected,t)
                if ((self.expected[0]-pos[0])*dx + (self.expected[1]-pos[1])*dy)>0:
                    return self.expected
                return
            x,y,w,h = m.bounds
            px,py = self.smart.previous
            gx,gy = self.smart.size
            goal = (clamp(round(self.center_pos[0]+(px-gx//2)*w/gx),x,x+w-1),
                    clamp(round(self.center_pos[1]+(py-gy//2)*h/gy),y,y+h-1))
            if self.guard_until is not None and self.guard_goal(pos,goal):
                return
            if goal!=pos and not m.move(*goal):
                self.reset()
                return
            self.expected=goal
            self.dwell(goal,t)
            return goal
        # More smoothing when aiming at a small target, less lag during a sweep.
        d = dist(raw, self.filtered)
        tau = c['smooth']*.00065 / (1 + .35*d)
        alpha = 1-exp(-max(.001,dt)/max(.0001,tau))
        old = self.filtered
        factor = alpha*max(0, 1-c['dead']*.01/max(d, .00001))
        self.filtered = tuple(a+(b-a)*factor for a,b in zip(old,raw))
        if t < self.freeze or pressing:
            if pressing:
                self.filtered = raw
                self.fx,self.fy = pos
            self.origin, self.center_pos = self.filtered, pos
            return
        absolute = c['absolute'] and not self.scroll
        a,b = self.origin if absolute else old
        dx,dy = a-self.filtered[0], self.filtered[1]-b
        for _ in range(c['rotation']//90):
            dx,dy = -dy,dx
        if self.scroll:
            self.scroll_sum += dy * (-1 if c['invert_y'] else 1)
            steps = int(self.scroll_sum/3)
            if steps and not self.test:
                m.scroll(-steps)
                self.scroll_sum -= steps*3
            return
        scale = .22 if self.precision else 1
        if not absolute:
            scale *= 1+c['accelerate']*.01*min(2,hypot(dx,dy))
        if absolute:
            self.fx,self.fy = self.center_pos
        self.fx += dx*c['speed_x']*scale*(-1 if c['invert_x'] else 1)
        self.fy += dy*c['speed_y']*scale*(-1 if c['invert_y'] else 1)
        x,y,w,h = m.bounds
        self.fx = clamp(self.fx, x, x+w-1)
        self.fy = clamp(self.fy, y, y+h-1)
        goal = round(self.fx), round(self.fy)
        if self.guard_until is not None and self.guard_goal(pos,goal):
            return
        if c['gravity'] and not self.test and hasattr(m,'snap') and not self.held:
            if not self.snap_at or dist(goal,self.snap_at)>9:
                self.snap_at, self.snap_time = goal,t
            elif t-self.snap_time >= c['snap']/1000:
                target = m.snap(goal)
                if target and dist(goal,target)<65:
                    goal = self.fx,self.fy = target
                    self.freeze = t+c['stick']/1000
                    self.snap_at = None
        if goal != pos:
            if not m.move(*goal):
                self.reset()
                return
            self.expected = goal
        self.dwell(goal,t)
        return goal
