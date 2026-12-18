"""Apply Huga Mouse's SmartNAV position estimator to relative mouse movement (opt-in session only)."""
import ctypes as c
from ctypes import wintypes as w
import sys
import os
import subprocess
import threading
import time
import json

from motion import SmartAxis
from nano_scroll import HoldScroll, ScrollOptions


EDGE = 64  # physical pixels
MAX_LAG = 144


def interior(point, screens):
    x, y = point
    for rect in screens:
        l,t,r,b = rect
        if l+EDGE <= x < r-EDGE and t+EDGE <= y < b-EDGE:
            return rect
    return None


class RelativeSmart:
    """Keep an estimate only while the cursor and target share one interior."""
    def __init__(self):
        self.clear()
        self.native_until = 0.

    def clear(self):
        self.target = self.displayed = self.axes = self.rect = None

    def release(self, now):
        self.clear()
        self.native_until = now + .09

    def accept(self, position, proposed, screens, now):
        if now < self.native_until:
            return False
        rect = interior(position, screens)
        if rect is None or interior(proposed, screens) != rect:
            self.release(now)
            return False
        if self.displayed is not None and (position != self.displayed or rect != self.rect):
            self.release(now)
            return False
        dx,dy = proposed[0]-position[0], proposed[1]-position[1]
        if not (dx or dy):
            return False
        if self.axes is None:
            self.rect = rect
            self.displayed = self.target = position
            self.axes = [SmartAxis(v) for v in position]
        goal = self.target[0]+dx, self.target[1]+dy
        # Let Windows take over for large sweeps and inconsistent coordinates.
        if (interior(goal, screens) != rect or
                max(abs(goal[i]-position[i]) for i in (0,1)) > MAX_LAG):
            self.release(now)
            return False
        self.target = goal
        return True

    def step(self, position, screens, smoothing, now):
        if self.axes is None:
            return None
        if position != self.displayed or interior(position,screens) != self.rect:
            self.release(now)
            return None
        out = list(position)
        for i, axis in enumerate(self.axes):
            estimate = axis.step(self.target[i], smoothing)
            if abs(estimate-position[i]) >= .75:
                out[i] = round(estimate)
        if interior(out,screens) != self.rect:
            self.release(now)
            return None
        self.displayed = tuple(out)
        return self.displayed if self.displayed != position else None


def filter_move(message, flags, extra):
    # Never consume button, wheel, injected, or Windows pen/touch messages.
    return message == 0x200 and not flags & 1 and extra & 0xffffff00 != 0xff515700


class ClickGuard:
    """Discard motion during a short press. Button events always pass through."""
    def __init__(self):
        self.until = 0.

    def button(self, message, now, delay):
        if message in (0x201, 0x204):
            self.until = now + min(500,max(0,delay))/1000
        elif message in (0x202, 0x205):
            self.until = 0.

    def holds(self, now, position, proposed, screens):
        if now >= self.until:
            return False
        # Never hold a cross-display move or pull the cursor back to its origin.
        x,y=position
        a,b=proposed
        if max(abs(a-x),abs(b-y))>64 or not any(
            l<=x<r and t<=y<bottom and l<=a<r and t<=b<bottom
            for l,t,r,bottom in screens):
            self.until=0.
            return False
        return True


def run(parent_id, settings, stop, ready):
    from windows import RelativeInput, prioritize_input
    prioritize_input()
    user = c.WinDLL('user32', use_last_error=True)
    kernel = c.WinDLL('kernel32', use_last_error=True)
    timer_resolution = c.WinDLL('winmm')
    # The hook supplies physical screen coordinates. Use that space on both
    # displays, without changing the Tk control panel's scaling context.
    user.SetThreadDpiAwarenessContext.restype=c.c_void_p
    if not user.SetThreadDpiAwarenessContext(c.c_void_p(-4)):
        raise c.WinError(c.get_last_error())
    def monitors():
        rectangles=[]
        @c.WINFUNCTYPE(w.BOOL,w.HANDLE,w.HDC,c.POINTER(w.RECT),w.LPARAM)
        def visit(m,dc,ptr,data):
            r=ptr.contents
            rectangles.append((r.left,r.top,r.right,r.bottom))
            return True
        if not user.EnumDisplayMonitors(None,None,visit,0) or not rectangles:
            raise c.WinError(c.get_last_error())
        return tuple(sorted(rectangles))
    screens=monitors()
    refresh_at=time.monotonic()+2
    LRESULT = c.c_ssize_t
    ULONG_PTR = c.c_size_t
    HOOK = c.WINFUNCTYPE(LRESULT, c.c_int, w.WPARAM, w.LPARAM)

    class Event(c.Structure):
        _fields_ = [('point',w.POINT), ('data',w.DWORD), ('flags',w.DWORD),
                    ('time',w.DWORD), ('extra',ULONG_PTR)]

    user.SetWindowsHookExW.argtypes = (c.c_int, HOOK, w.HMODULE, w.DWORD)
    user.SetWindowsHookExW.restype = w.HANDLE
    user.CallNextHookEx.argtypes = (w.HANDLE, c.c_int, w.WPARAM, w.LPARAM)
    user.CallNextHookEx.restype = LRESULT
    user.UnhookWindowsHookEx.argtypes = (w.HANDLE,)
    user.GetPhysicalCursorPos.argtypes = (c.POINTER(w.POINT),)
    user.SetTimer.argtypes = (w.HWND, ULONG_PTR, w.UINT, c.c_void_p)
    user.SetTimer.restype = ULONG_PTR
    user.KillTimer.argtypes = (w.HWND, ULONG_PTR)
    kernel.GetModuleHandleW.argtypes = (w.LPCWSTR,)
    kernel.GetModuleHandleW.restype = w.HMODULE
    kernel.OpenProcess.argtypes = (w.DWORD, w.BOOL, w.DWORD)
    kernel.OpenProcess.restype = w.HANDLE
    kernel.WaitForSingleObject.argtypes = (w.HANDLE, w.DWORD)
    kernel.WaitForSingleObject.restype = w.DWORD
    kernel.CloseHandle.argtypes = (w.HANDLE,)

    def cursor():
        point = w.POINT()
        if not user.GetPhysicalCursorPos(c.byref(point)):
            raise c.WinError(c.get_last_error())
        return point.x, point.y

    smart = RelativeSmart()
    guard = ClickGuard()
    scroll = HoldScroll()
    release_flag = 0
    release_after = 0.
    def send(flag, data=0):
        event=RelativeInput(flags=flag,data=data)
        return user.SendInput(1,c.byref(event),c.sizeof(event))==1

    def release_tap():
        nonlocal release_flag
        if release_flag and send(release_flag):
            release_flag=0

    def right_tap(now):
        nonlocal release_flag,release_after
        release_tap()
        # The hook reports logical buttons, SendInput expects physical ones.
        down=2 if user.GetSystemMetrics(23) else 8
        if not release_flag and send(down):
            release_flag=down<<1
            release_after=now+.055
    failed = False

    WH_MOUSE_LL = 14
    WM_MOUSEMOVE = 0x0200
    WM_TIMER = 0x0113
    WAIT_TIMEOUT = 258

    writing = False
    last_tick = time.monotonic()
    @HOOK
    def on_move(code, message, data):
        nonlocal failed
        if code == 0 and not writing and not failed:
            now = time.monotonic()
            event = c.cast(data, c.POINTER(Event)).contents
            physical=not event.flags & 1 and event.extra & 0xffffff00 != 0xff515700
            active=settings[0] and not stop.is_set() and now-last_tick<.08
            if not active or not settings[2].enabled or scroll.expired(now):
                scroll.cancel()
            if physical and active and settings[2].enabled:
                if message==0x204:
                    smart.clear()
                    guard.until=0
                    scroll.begin(now,settings[2])
                    return 1
                if message==0x205 and scroll.options:
                    smart.clear()
                    if scroll.finish(now):
                        right_tap(now)
                    return 1
                if message==0x201:
                    scroll.cancel()
            if message != WM_MOUSEMOVE:
                smart.clear()
                guard.button(message,now,settings[1] if settings[0] else 0)
            elif active:
                if filter_move(message, event.flags, event.extra):
                    try:
                        position=cursor()
                        proposed=(event.point.x,event.point.y)
                        if scroll.options:
                            dx,dy=scroll.move(now,proposed[0]-position[0],proposed[1]-position[1])
                            if dx:
                                send(0x1000,120*dx)
                            if dy:
                                send(0x0800,120*dy)
                            return 1
                        if release_flag:
                            return 1
                        if settings[1] and guard.holds(now,position,proposed,screens):
                            return 1
                        if smart.accept(position,proposed,screens,now):
                            return 1
                    except Exception:
                        smart.clear()
                        failed = True
                else:
                    smart.release(now)
            else:
                smart.release(now)
        return user.CallNextHookEx(None, code, message, data)

    parent = kernel.OpenProcess(0x00100000, False, parent_id)
    if not parent:
        raise c.WinError(c.get_last_error())
    hook = timer = None
    high_resolution = timer_resolution.timeBeginPeriod(1)==0
    try:
        timer = user.SetTimer(None, 0, 12, None)
        if not timer:
            raise c.WinError(c.get_last_error())
        hook = user.SetWindowsHookExW(WH_MOUSE_LL, on_move, kernel.GetModuleHandleW(None), 0)
        if not hook:
            raise c.WinError(c.get_last_error())
        ready.set()
        msg = w.MSG()
        while (received := user.GetMessageW(c.byref(msg), None, 0, 0)) > 0:
            if msg.message != WM_TIMER:
                user.TranslateMessage(c.byref(msg))
                user.DispatchMessageW(c.byref(msg))
                continue
            now=time.monotonic()
            if release_flag and now>=release_after:
                release_tap()
                if release_flag:
                    raise OSError('Could not release the secondary button')
            if scroll.expired(now) or not settings[0] or not settings[2].enabled:
                scroll.cancel()
            if now-last_tick>.08:
                smart.release(now)
            last_tick=now
            if now>=refresh_at:
                refresh_at=now+2
                updated=monitors()
                if updated!=screens:
                    screens=updated
                    smart.release(now)
            if stop.is_set() or kernel.WaitForSingleObject(parent, 0) != WAIT_TIMEOUT:
                return
            if failed:
                raise OSError('The Nano cursor could not be read.')
            if settings[0]==0:
                smart.clear()
            if smart.axes is None:
                continue
            position = cursor()
            destination = smart.step(position, screens, settings[0], now)
            if destination is not None:
                if cursor()!=position or smart.displayed!=destination:
                    smart.release(now)
                    continue
                writing = True
                try:
                    ok = user.SetPhysicalCursorPos(*destination)
                finally:
                    writing = False
                if not ok:
                    raise c.WinError(c.get_last_error())
                if cursor()!=destination:
                    smart.release(now)
        if received < 0:
            raise c.WinError(c.get_last_error())
    finally:
        if hook:
            user.UnhookWindowsHookEx(hook)
        release_tap()
        if timer:
            user.KillTimer(None, timer)
        if high_resolution:
            timer_resolution.timeEndPeriod(1)
        kernel.CloseHandle(parent)


class Session:
    """Own one filter at a time. Keep the input hook independent of the Tk loop."""
    def __init__(self, strength, delay=0, scroll=ScrollOptions()):
        args = [str(os.getpid()), str(strength), str(delay), scroll.encode()]
        if getattr(sys, 'frozen', False):
            command = [sys.executable, '--nano-smart-worker', *args]
        else:
            command = [sys.executable, '-B', '-E', __file__, *args]
        self.proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW)
        self.ready = threading.Event()
        self.started = time.monotonic()
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        with self.proc.stdout as pipe:
            if pipe.readline().strip() == b'ready':
                self.ready.set()

    def update(self, strength, delay=0, scroll=ScrollOptions()):
        self.proc.stdin.write(('%d %d %s\n' % (strength,delay,scroll.encode())).encode('ascii'))
        self.proc.stdin.flush()

    def close(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=.45)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            self.proc.wait(timeout=1)


def serve(parent, strength, delay, scroll, stdin, stdout):
    settings=[strength,delay,scroll]
    stop, ready=threading.Event(), threading.Event()
    worker=threading.Thread(target=run,args=(parent,settings,stop,ready),daemon=True)
    worker.start()
    if not ready.wait(2):
        stop.set()
        return
    def receive():
        try:
            for line in stdin:
                raw_value,raw_hold,raw_scroll=line.split(maxsplit=2)
                value,hold=int(raw_value),int(raw_hold)
                if (value==0 or 10<=value<=120) and 0<=hold<=500:
                    settings[:]=[value,hold,ScrollOptions(**json.loads(raw_scroll))]
        finally:
            stop.set()
    threading.Thread(target=receive,daemon=True).start()
    print('ready',file=stdout,flush=True)
    worker.join()


def worker(args, stdin, stdout):
    parent, strength, delay, scroll = args
    serve(int(parent), int(strength), int(delay), ScrollOptions(**json.loads(scroll)), stdin, stdout)


if __name__=='__main__':
    worker(sys.argv[1:], sys.stdin, sys.stdout)
