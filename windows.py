from language import tr
from motion import DesktopUnavailable
import ctypes as c
from ctypes import wintypes as w
import io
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
BRIDGE = Path(__file__).resolve().with_name("Camera.exe")
CALLBACK = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def prioritize_input():
    """Best effort, scoped to a dedicated worker for its lifetime."""
    K.GetCurrentThread.restype = w.HANDLE
    K.SetThreadPriority.argtypes = (w.HANDLE, c.c_int)
    return bool(K.SetThreadPriority(K.GetCurrentThread(), 1))  # THREAD_PRIORITY_ABOVE_NORMAL


def program_files():
    shell = c.WinDLL('shell32')
    path = c.create_unicode_buffer(260)
    for folder in (0x2a, 0x26):  # Program Files (x86), then Program Files
        if shell.SHGetFolderPathW(None, folder, None, 0, path) == 0:
            return Path(path.value)
    raise OSError(tr('Could not locate Program Files'))


SN = program_files() / 'NaturalPoint/SmartNav/SmartNAV.exe'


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
        subprocess.Popen([str(SN)], cwd=SN.parent, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
        self.pending_up = set()

    def send(self, event):
        if U.SendInput(1, c.byref(event), c.sizeof(event)) != 1:
            raise DesktopUnavailable(tr('The system did not accept the movement'))
        return True

    def relative(self,dx,dy):
        event = RelativeInput(dx=dx,dy=dy,flags=1)
        return self.send(event)

    def pos(self):
        p = w.POINT()
        if not U.GetCursorPos(c.byref(p)):
            raise DesktopUnavailable(tr('Pointer unavailable'))
        return p.x, p.y

    def move(self, x, y):
        if not U.SetCursorPos(round(x), round(y)):
            raise DesktopUnavailable(tr('Pointer unavailable'))
        return True

    def resume_output(self):
        self.pos()
        for key in tuple(self.pending_up):
            self.button(key, False)
        if self.pending_up:
            raise DesktopUnavailable(tr('Pointer unavailable'))

    def button(self, key, down):
        if down and self.test_canvas is not None:
            U.WindowFromPoint.argtypes = [w.POINT]
            if U.WindowFromPoint(w.POINT(*self.pos())) != self.test_canvas:
                return
        if down:
            flags = self.button_flags.get(key)
            if not flags:
                flags = {'left': 2, 'right': 8, 'middle': 32}[key]
                if key != 'middle' and U.GetSystemMetrics(23):  # SM_SWAPBUTTON
                    flags = 8 if key == 'left' else 2
            self.send(RelativeInput(flags=flags))
            self.button_flags[key] = flags
            return
        flags = self.button_flags.get(key)
        if not flags:
            return
        try:
            self.send(RelativeInput(flags=flags << 1))
        except DesktopUnavailable:
            self.pending_up.add(key)
            return
        self.button_flags.pop(key)
        self.pending_up.discard(key)

    def scroll(self, step):
        self.send(RelativeInput(flags=0x800, data=step*120))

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
        # The camera DLL also has its own producer threads. Give the bridge
        # scheduling priority from startup, before it creates those threads.
        flags = subprocess.CREATE_NO_WINDOW | subprocess.ABOVE_NORMAL_PRIORITY_CLASS
        self.p = subprocess.Popen([str(BRIDGE)], stdin=-1, stdout=-1, stderr=-1,
                                  creationflags=flags, bufsize=0)
        # Raw FileIO iteration reads one byte at a time. Buffer only the frame
        # stream so commands stay immediate even when the child is exiting.
        self.output = io.BufferedReader(self.p.stdout)

    def frames(self):
        for line in self.output:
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
        for stream in (self.p.stdin, self.output, self.p.stderr):
            stream.close()
