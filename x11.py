"""Xorg backend. XTest works with ordinary user permissions on a local X display."""
from language import tr
import ctypes as c
import os
from smartnav_usb import Source


class Mouse:
    def __init__(self):
        if os.environ.get('XDG_SESSION_TYPE') == 'wayland':
            raise RuntimeError(tr('Select Xorg at login. Wayland is not supported yet.'))
        self.x = x = c.CDLL('libX11.so.6')
        self.xt = c.CDLL('libXtst.so.6')
        x.XOpenDisplay.restype = c.c_void_p
        self.d = d = c.c_void_p(x.XOpenDisplay(None))
        if not d:
            raise RuntimeError(tr('Could not connect to X11'))
        self.root = c.c_ulong(x.XDefaultRootWindow(d))
        i = x.XDefaultScreen(d)
        self.bounds = 0,0,x.XDisplayWidth(d,i),x.XDisplayHeight(d,i)
        self.keymap = c.create_string_buffer(32)

    def pos(self):
        r,child = c.c_ulong(),c.c_ulong()
        values = [c.c_int() for _ in range(5)]
        if not self.x.XQueryPointer(self.d,self.root,c.byref(r),c.byref(child),*[c.byref(v) for v in values]):
            raise IOError(tr('Could not read pointer position'))
        return values[0].value,values[1].value

    def move(self,x,y):
        ok = self.xt.XTestFakeMotionEvent(self.d,-1,round(x),round(y),c.c_ulong(0))
        self.x.XFlush(self.d)
        return bool(ok)

    def relative(self,dx,dy):
        ok = self.xt.XTestFakeRelativeMotionEvent(self.d,dx,dy,c.c_ulong(0))
        self.x.XFlush(self.d)
        return bool(ok)

    def _button(self,number,down):
        self.xt.XTestFakeButtonEvent(self.d,number,int(down),c.c_ulong(0))
        self.x.XFlush(self.d)

    def button(self,key,down):
        self._button({'left':1,'middle':2,'right':3}[key],down)

    def scroll(self,step):
        for _ in range(abs(step)):
            for down in (True,False):
                self._button(4 if step>0 else 5,down)

    def poll(self):
        self.x.XQueryKeymap(self.d,self.keymap)

    def key(self,code):
        if 112 <= code <= 135:
            sym = 0xffbe + code-112
        else:
            sym = {8:0xff08,27:0xff1b,91:0xffeb,92:0xffec}.get(code,code)
        k = self.x.XKeysymToKeycode(self.d,c.c_ulong(sym))
        return bool(k and self.keymap.raw[k//8] & (1<<(k%8)))

    def beep(self):
        self.x.XBell(self.d,0)
        self.x.XFlush(self.d)
