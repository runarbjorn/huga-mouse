from language import tr
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import time

U = c.WinDLL("user32", use_last_error=True)
K = c.WinDLL("kernel32", use_last_error=True)
U.SetProcessDPIAware()
K.OpenProcess.restype = w.HANDLE
K.QueryFullProcessImageNameW.argtypes = (w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD))
K.CloseHandle.argtypes = (w.HANDLE,)
SN = Path(os.environ.get('ProgramFiles(x86)',os.environ['ProgramFiles'])) / "NaturalPoint/SmartNav/SmartNAV.exe"
BRIDGE = Path(__file__).resolve().with_name("Camera.exe")
CALLBACK = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def vendor():
    result = []
    @CALLBACK
    def visit(hwnd, _):
        name = c.create_unicode_buffer(256)
        U.GetWindowTextW(hwnd, name, len(name))
        if name.value != "NaturalPoint":
            return True
        pid = w.DWORD()
        U.GetWindowThreadProcessId(hwnd, c.byref(pid))
        handle = K.OpenProcess(0x1000, False, pid)
        path, n = c.create_unicode_buffer(1024), w.DWORD(1024)
        if handle:
            try:
                if K.QueryFullProcessImageNameW(handle, 0, path, c.byref(n)) and Path(path.value) == SN:
                    result.append((hwnd, pid.value))
            finally:
                K.CloseHandle(handle)
        return True
    U.EnumWindows(visit, 0)
    return result


def close_original():
    for hwnd, pid in vendor():
        # Prefer normal exit. Close only a verified instance, even with UIAccess.
        handle = K.OpenProcess(0x1000 | 0x100000 | 1, False, pid)
        if not handle:
            raise c.WinError(c.get_last_error())
        try:
            path, n = c.create_unicode_buffer(1024), w.DWORD(1024)
            if not K.QueryFullProcessImageNameW(handle, 0, path, c.byref(n)) or Path(path.value) != SN:
                raise RuntimeError(tr('Unexpected SmartNAV path'))
            U.PostMessageW(hwnd, 0x10, 0, 0)
            if K.WaitForSingleObject(w.HANDLE(handle), 1400) == 258:
                if not K.TerminateProcess(w.HANDLE(handle), 0):
                    raise c.WinError(c.get_last_error())
                K.WaitForSingleObject(w.HANDLE(handle), 1800)
        finally:
            K.CloseHandle(handle)
    time.sleep(.25)


def restore():
    if not SN.is_file():
        return
    if not vendor():
        shell = c.WinDLL("shell32")
        result = shell.ShellExecuteW(None, "open", str(SN), None, str(SN.parent), 1)
        if result <= 32:
            raise RuntimeError(tr('Could not start SmartNAV (%s)') % result)
        for _ in range(60):
            if vendor():
                return
            time.sleep(.1)
        raise RuntimeError(tr('SmartNAV did not respond'))


class RelativeInput(c.Structure):
    # INPUT with its largest union member, MOUSEINPUT. Native pointer alignment.
    _fields_ = [('type',w.DWORD), ('dx_align',c.c_size_t*0), ('dx',w.LONG), ('dy',w.LONG),
                ('data',w.DWORD), ('flags',w.DWORD), ('time',w.DWORD), ('extra',c.c_size_t)]


def logical_size():
    switch = U.SetThreadDpiAwarenessContext
    switch.restype = c.c_void_p
    switch.argtypes = [c.c_void_p]
    previous = switch(-1)
    try:
        return U.GetSystemMetrics(0), U.GetSystemMetrics(1)
    finally:
        if previous:
            switch(previous)


class Mouse:
    test_canvas=None
    def __init__(self):
        self.bounds = tuple(U.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        self.logical_size = logical_size()
        self.button_flags = {}

    def relative(self,dx,dy):
        event = RelativeInput(dx=dx,dy=dy,flags=1)
        return U.SendInput(1,c.byref(event),c.sizeof(event))==1

    def pos(self):
        p = w.POINT()
        if not U.GetCursorPos(c.byref(p)):
            raise OSError(tr('Pointer unavailable'))
        return p.x, p.y

    def move(self, x, y):
        return bool(U.SetCursorPos(round(x), round(y)))

    def button(self, key, down):
        if down and self.test_canvas is not None:
            U.WindowFromPoint.argtypes = [w.POINT]
            if U.WindowFromPoint(w.POINT(*self.pos())) != self.test_canvas:
                return
        if down:
            flags = {'left': 2, 'right': 8, 'middle': 32}[key]
            if key != 'middle' and U.GetSystemMetrics(23):  # SM_SWAPBUTTON
                flags = 8 if key == 'left' else 2
            self.button_flags[key] = flags
        else:
            flags = self.button_flags.pop(key, 0) << 1
        if flags:
            U.mouse_event(flags, 0, 0, 0, 0)

    def scroll(self, step):
        U.mouse_event(0x800, 0, 0, step*120, 0)

    def key(self, code):
        return bool(U.GetAsyncKeyState(code) & 0x8000)

    def beep(self):
        U.MessageBeep(0)

    def snap(self, pos):
        U.WindowFromPoint.argtypes = [w.POINT]
        h = U.WindowFromPoint(w.POINT(*pos))
        name, rect = c.create_unicode_buffer(128), w.RECT()
        if (h and U.GetClassNameW(h,name,len(name)) and name.value.lower() in
                ('button','combobox','tkbutton','tkmenubutton','tkcheckbutton')
                and U.GetWindowRect(h, c.byref(rect))):
            return (rect.left+rect.right)//2, (rect.top+rect.bottom)//2


class Source:
    def __init__(self):
        self.p = subprocess.Popen([str(BRIDGE)], stdin=-1, stdout=-1, stderr=-1,
                                  creationflags=subprocess.CREATE_NO_WINDOW, bufsize=0)

    def frames(self):
        for line in self.p.stdout:
            values = line.split()
            points = list(map(float, values[1:]))
            yield int(values[0]), list(zip(points[::3], points[1::3], points[2::3]))
        raise RuntimeError(self.p.stderr.read().decode(errors='replace').strip() or tr('Camera stopped'))

    def command(self, text):
        self.p.stdin.write((str(text)+"\n").encode("ascii"))

    def close(self):
        try:
            self.command('stop')
            self.p.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            self.p.kill()
            self.p.wait()
        for stream in (self.p.stdin, self.p.stdout, self.p.stderr):
            stream.close()
