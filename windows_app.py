"""Entry point for the packaged, interactive Windows accessibility application."""
import ctypes as c
from ctypes import wintypes as w
import msvcrt
import os
from pathlib import Path
import sys
import time


def ui_access(kernel):
    token = w.HANDLE()
    security = c.WinDLL('advapi32', use_last_error=True)
    if not security.OpenProcessToken(w.HANDLE(-1), 8, c.byref(token)):
        raise c.WinError(c.get_last_error())
    try:
        value = w.DWORD()
        size = w.DWORD()
        if not security.GetTokenInformation(token, 26, c.byref(value), 4, c.byref(size)):
            raise c.WinError(c.get_last_error())
        return bool(value.value)
    finally:
        kernel.CloseHandle(token)


def prepare_environment(kernel):
    base = Path(sys.executable).resolve().parent / '_internal'
    if Path(sys._MEIPASS).resolve() != base:
        raise RuntimeError('Huga Mouse expects its resources in the installed internal directory')
    os.chdir(base)
    # Do not use the caller's search paths or profiling hooks in UIAccess helpers.
    system = c.create_unicode_buffer(260)
    size = kernel.GetSystemDirectoryW(system, len(system))
    if not 0 < size < len(system):
        raise c.WinError(c.get_last_error())
    if not kernel.SetDefaultDllDirectories(0x1000):  # LOAD_LIBRARY_SEARCH_DEFAULT_DIRS
        raise c.WinError(c.get_last_error())
    os.environ['PATH'] = os.pathsep.join((str(base), system.value))
    for key in tuple(os.environ):
        if key in ('DEVPATH', 'APPDOMAIN_MANAGER_ASM', 'APPDOMAIN_MANAGER_TYPE',
                   'TCLLIBPATH', 'TCL_PACKAGE_PATH', 'TCL_TZ') or key.startswith(
                ('COR_', 'CORECLR_', 'COMPLUS_', 'DOTNET_')):
            del os.environ[key]
    os.environ['TCL_LIBRARY'] = str(base / '_tcl_data')
    os.environ['TK_LIBRARY'] = str(base / '_tk_data')


def smart_worker(kernel, args):
    import nano_smart

    # The windowed bootloader leaves Python's standard streams unset.
    kernel.GetStdHandle.argtypes = (w.DWORD,)
    kernel.GetStdHandle.restype = w.HANDLE
    kernel.GetFileType.argtypes = (w.HANDLE,)
    read = kernel.GetStdHandle(-10)
    write = kernel.GetStdHandle(-11)
    if kernel.GetFileType(read) != 3 or kernel.GetFileType(write) != 3:
        return 2
    stdin = open(msvcrt.open_osfhandle(read, os.O_RDONLY), 'r', encoding='ascii')
    stdout = open(msvcrt.open_osfhandle(write, os.O_WRONLY), 'w', encoding='ascii')
    nano_smart.worker(args, stdin, stdout)
    # The reader may still be waiting for its parent's next command.
    os._exit(0)


def main():
    if not getattr(sys, 'frozen', False):
        raise RuntimeError('Use hugamus.py for development')
    kernel = c.WinDLL('kernel32', use_last_error=True)
    kernel.CloseHandle.argtypes = (w.HANDLE,)
    prepare_environment(kernel)
    args = sys.argv[1:]
    if args[:1] == ['--nano-smart-worker']:
        return smart_worker(kernel, args[1:])
    if '--is' in args:
        os.environ['HUGAMOUSE_LANG'] = 'is'
    import hugamus
    import tray

    class Window(hugamus.tk.Tk):
        def readprofile(self, *args):
            # Tk normally evaluates the user's Tcl and Python profile scripts here.
            pass

    if '--verify' in args:
        root = Window()
        root.withdraw()
        app = hugamus.App(root, True)
        root.update_idletasks()
        app.close()
        return 0 if ui_access(kernel) else 5

    kernel.CreateMutexW.argtypes = (w.LPVOID, w.BOOL, w.LPCWSTR)
    kernel.CreateMutexW.restype = w.HANDLE
    single = kernel.CreateMutexW(None, False, r'Local\HugaMus.Control')
    result = c.get_last_error()
    if not single:
        raise c.WinError(result)
    try:
        if result == 183:
            tray.U.FindWindowW.argtypes = (w.LPCWSTR, w.LPCWSTR)
            tray.U.FindWindowW.restype = w.HWND
            tray.U.GetWindowThreadProcessId.argtypes = (w.HWND, c.POINTER(w.DWORD))
            tray.U.PostMessageW.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM)
            for _ in range(30):
                window = tray.U.FindWindowW(tray.NAME, None)
                if window:
                    pid = w.DWORD()
                    tray.U.GetWindowThreadProcessId(window, c.byref(pid))
                    tray.U.AllowSetForegroundWindow(pid)
                    if tray.U.PostMessageW(window, tray.REOPEN, 0, 0):
                        break
                time.sleep(.1)
            return 0
        root = Window()
        preview = '--preview' in args
        app = hugamus.App(root, preview)
        if '--start' in args:
            def start():
                if app.device == 'nano':
                    app.login()
                else:
                    app.begin(automatic=True)
                if app.source and app.tray and app.tray.ready:
                    app.hide()
            root.after(250, start)
        if '--trial' in args:
            root.after(250, lambda: app.begin(True))
        if '--click-test' in args:
            root.after(250, app.click_test)
        if preview:
            root.after(1200, app.close)
        root.mainloop()
        return 0
    finally:
        kernel.CloseHandle(single)


if __name__ == '__main__':
    sys.exit(main())
