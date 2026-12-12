"""Opt-in Windows desktop regression. Sends one real click on this test's own minimize button."""
import ctypes as c
from ctypes import wintypes as w
from unittest.mock import patch
import time
import threading
import tkinter as tk
import sys
from hugamus import App, platform
from motion import defaults

U = platform.U
def minimize_point(hwnd):
    class Title(c.Structure):
        _fields_=[('size',w.DWORD),('bar',w.RECT),('state',w.DWORD*6),('rects',w.RECT*6)]
    title=Title()
    title.size=c.sizeof(title)
    U.SendMessageW(hwnd,0x33f,0,c.byref(title))
    r=title.rects[2]
    assert r.right>r.left and r.bottom>r.top
    return (r.left+r.right)//2,(r.top+r.bottom)//2


class Camera:
    def command(self,_): pass
    def close(self): self.done=True
    def frames(self):
        self.done=False
        for i in range(250):
            if self.done:
                return
            yield (4 if 40<=i<50 else 12),[(320-i*.04,240,50)]
            time.sleep(.01)


class LocalMouse:
    bounds=0,0,3840,2160
    logical_size=2560,1440
    def __init__(self):
        self.events=[]
        self.position=1000
        self.mouse=platform.Mouse()
        self.held=False
    def pos(self):return self.position,500
    def relative(self,x,y):
        self.position+=x
        return True
    def key(self,_):return False
    def button(self,key,down):
        self.events.append((down,time.monotonic()))
        print('switch',down,'thread',threading.current_thread().name,'cursor',self.mouse.pos(),
              'foreground', U.GetForegroundWindow()==self.hwnd,'held',self.mouse.key(1),flush=True)
        if down:
            U.WindowFromPoint.argtypes=[w.POINT]
            if self.mouse.pos()!=self.point or U.WindowFromPoint(w.POINT(*self.point))!=self.hwnd:
                raise AssertionError('Refusing click outside test title bar')
            self.held=True
            self.mouse.button('left',True)
        else:
            self.up()
    def up(self):
        if self.held:
            self.mouse.button('left',False)
            self.held=False


def check():
    root=tk.Tk()
    mouse=LocalMouse()
    root.attributes('-topmost',True)
    with patch.object(platform,'vendor',return_value=[]),patch.object(platform,'Source',Camera),\
         patch.object(platform,'Mouse',return_value=mouse),patch('hugamus.subprocess.run'):
        app=App(root)
        app.device='legacy'
        app.cfg=dict(defaults(),classic=True)
        root.geometry('+120+100')
        root.update()
        app.begin()
        root.update()
        root.focus_force()
        root.bind('<Unmap>',lambda e:print('Unmap',root.state(),flush=True) if e.widget is root else None,add=True)
        hwnd=mouse.hwnd=U.GetAncestor(root.winfo_id(),2)
        point=minimize_point(hwnd)
        mouse.point=point
        mouse.mouse.move(*point)
        root.update()
        assert minimize_point(hwnd)==point
        print('target',point,'hwnd',hwnd,root.geometry(),flush=True)
        mouse.before=mouse.position
        cancelled=threading.Event()
        finished=threading.Event()
        def rescue():
            if not finished.wait(1.25) and U.IsWindowVisible(hwnd) and not U.IsIconic(hwnd):
                cancelled.set()
                print('fallback',flush=True)
                mouse.up()
                if not finished.wait(2):
                    import os
                    os._exit(2)
        threading.Thread(target=rescue,daemon=True).start()
        root.after(900,lambda:print('after',root.state(),root.geometry(),app.input_error,mouse.position,flush=True))
        root.after(1550,root.quit)
        root.mainloop()
        finished.set()
        iconic=root.state()=='withdrawn' and not U.IsWindowVisible(hwnd) and app.tray.ready
        app.close()
        print('events',mouse.events,'emergency cancel',cancelled.is_set(),'minimized',iconic,'motion',mouse.position-1000,flush=True)
        assert not cancelled.is_set() and iconic
        assert [e[0] for e in mouse.events]==[True,False]
        assert mouse.events[1][1]-mouse.events[0][1]<.4
        assert mouse.position>mouse.before+80


if __name__=='__main__' and sys.argv[1:]==['--desktop']:
    import subprocess
    m=platform.Mouse()
    origin=m.pos()
    assert not m.key(1) and platform.vendor()
    try:
        platform.close_original()
        subprocess.run([sys.executable,'-B','-c','from check_minimize import check; check()'],
                       check=True,timeout=30)
    finally:
        if m.key(1):
            m.button('left',False)
        m.move(*origin)
        platform.restore()
        print('SmartNAV restored',platform.vendor(),flush=True)
