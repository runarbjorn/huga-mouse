"""Windows notification icon. Native callbacks only queue work for the Tk event loop."""
from language import tr
import ctypes as c
from ctypes import wintypes as w
from collections import deque
from pathlib import Path

U = c.WinDLL('user32',use_last_error=True)
S = c.WinDLL('shell32',use_last_error=True)
K = c.WinDLL('kernel32',use_last_error=True)
LRESULT = c.c_ssize_t
PROC = c.WINFUNCTYPE(LRESULT,w.HWND,w.UINT,w.WPARAM,w.LPARAM)
NAME = 'HugaMus.Notification.1'
CALLBACK, REOPEN = 0x8001,0x8002


class WindowClass(c.Structure):
    _fields_=[('style',w.UINT),('proc',PROC),('extra',c.c_int),('window_extra',c.c_int),
              ('instance',w.HINSTANCE),('icon',w.HICON),('cursor',w.HANDLE),('bg',w.HBRUSH),
              ('menu',w.LPCWSTR),('name',w.LPCWSTR)]


class IconData(c.Structure):
    _fields_=[('size',w.DWORD),('window',w.HWND),('id',w.UINT),('flags',w.UINT),
              ('callback',w.UINT),('icon',w.HICON),('tip',w.WCHAR*128),
              ('state',w.DWORD),('mask',w.DWORD),('info',w.WCHAR*256),
              ('version',w.UINT),('title',w.WCHAR*64),('info_flags',w.DWORD),
              ('guid',c.c_byte*16),('balloon',w.HICON)]


K.GetModuleHandleW.restype=w.HMODULE
U.LoadImageW.restype=w.HANDLE
U.CreateWindowExW.restype=w.HWND
U.CreateWindowExW.argtypes=[w.DWORD,w.LPCWSTR,w.LPCWSTR,w.DWORD,c.c_int,c.c_int,c.c_int,c.c_int,
                            w.HWND,w.HMENU,w.HINSTANCE,c.c_void_p]
U.DefWindowProcW.restype=LRESULT
U.DefWindowProcW.argtypes=[w.HWND,w.UINT,w.WPARAM,w.LPARAM]
U.CreatePopupMenu.restype=w.HMENU
U.AppendMenuW.argtypes=[w.HMENU,w.UINT,c.c_size_t,w.LPCWSTR]
U.TrackPopupMenu.argtypes=[w.HMENU,w.UINT,c.c_int,c.c_int,c.c_int,w.HWND,c.c_void_p]
U.DestroyMenu.argtypes=[w.HMENU]
U.DestroyIcon.argtypes=[w.HICON]
U.UnregisterClassW.argtypes=[w.LPCWSTR,w.HINSTANCE]


class Tray:
    def __init__(self,can_restore=False):
        self.can_restore=can_restore
        self.pending=deque()
        self.active=self.paused=self.ready=False
        self.taskbar=U.RegisterWindowMessageW('TaskbarCreated')
        self.proc=PROC(self.dispatch)
        self.instance=K.GetModuleHandleW(None)
        cls=WindowClass(proc=self.proc,instance=self.instance,name=NAME)
        if not U.RegisterClassW(c.byref(cls)):
            raise c.WinError(c.get_last_error())
        self.icon=U.LoadImageW(None,str(Path(__file__).with_name('hugamus.ico')),1,
                               U.GetSystemMetrics(49),U.GetSystemMetrics(50),0x10)
        self.hwnd=U.CreateWindowExW(0x80,NAME,'',0,0,0,0,0,None,None,self.instance,None)
        if not self.hwnd or not self.icon:
            self.close()
            raise OSError(tr('Cannot load the notification area icon'))
        self.data=IconData(size=c.sizeof(IconData),window=self.hwnd,id=1,flags=7,
                           callback=CALLBACK,icon=self.icon,tip=tr('Huga Mouse'))
        self.add()

    def add(self):
        self.ready=bool(S.Shell_NotifyIconW(0,c.byref(self.data)))

    def update(self,active,paused,status):
        self.active,self.paused=active,paused
        tip=(tr('Huga Mouse  ·  ')+status)[:125]
        if self.data.tip!=tip and self.ready:
            self.data.tip=tip
            if not S.Shell_NotifyIconW(1,c.byref(self.data)):
                self.add()

    def dispatch(self,h,msg,wp,lp):
        if msg==self.taskbar and hasattr(self,'data'):
            self.add()
            return 0
        if msg==REOPEN:
            self.pending.append('show')
            return 0
        if msg==CALLBACK:
            if lp in (0x202,0x203,0x400,0x401):
                self.pending.append('show')
            elif lp in (0x205,0x7b):
                self.menu()
            return 0
        return U.DefWindowProcW(h,msg,wp,lp)

    def menu(self):
        pos=w.POINT()
        U.GetCursorPos(c.byref(pos))
        menu=U.CreatePopupMenu()
        actions={1:'show',2:'pause',3:'center',4:'mini',5:'restore',6:'exit'}
        try:
            def item(key,title,enabled=True):
                U.AppendMenuW(menu,0 if enabled else 1,key,title)
            item(1,tr('Open Huga Mouse'))
            U.AppendMenuW(menu,0x800,0,None)
            item(2,tr('Resume') if self.paused else tr('Pause tracking'),self.active)
            if not getattr(self,'pointer_only',False):
                item(3,tr('Center pointer'),self.active)
            item(4,tr('Mini panel'))
            U.AppendMenuW(menu,0x800,0,None)
            if self.can_restore:
                item(5,tr('Back to SmartNAV'))
            item(6,tr('Quit Huga Mouse'))
            U.SetForegroundWindow(self.hwnd)
            command=U.TrackPopupMenu(menu,0x102,pos.x,pos.y,0,self.hwnd,None)
            U.PostMessageW(self.hwnd,0,0,0)
            if command in actions:
                self.pending.append(actions[command])
        finally:
            U.DestroyMenu(menu)

    def close(self):
        if hasattr(self,'data'):
            S.Shell_NotifyIconW(2,c.byref(self.data))
        if self.hwnd:
            U.DestroyWindow(self.hwnd)
        if self.icon:
            U.DestroyIcon(self.icon)
        U.UnregisterClassW(NAME,self.instance)
        self.ready=False
