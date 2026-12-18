"""Interactive desktop smoke check for the control panel. Does not open the camera."""
import os
import time
import tkinter as tk
from unittest.mock import patch
from hugamus import App, WIN
from motion import defaults


def check():
    r=tk.Tk()
    r.geometry('+75+75')
    from contextlib import ExitStack
    from pathlib import Path
    import tempfile
    with ExitStack() as stack:
        stack.enter_context(patch('profiles.read',return_value=('Demo',{'Demo':dict(defaults(),classic=True)})))
        stack.enter_context(patch.dict(os.environ,{'HUGAMOUSE_INPUT':'usb'}))
        if WIN:
            root=Path(stack.enter_context(tempfile.TemporaryDirectory()))
            stack.enter_context(patch('profiles.BASE',root))
            stack.enter_context(patch('windows.SN',root/'absent.exe'))
        a=App(r)
    errors=[]
    r.report_callback_exception=lambda kind,value,tb:errors.append(value)
    def spin(seconds=.12):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            r.update()
            time.sleep(.01)
        assert not errors,errors
    try:
        spin()
        print('screen',r.geometry(),flush=True)
        assert a.device=='usb' and 'legacy' not in a.options and not a.can_restore
        for i in range(6):
            a.nav[i].invoke()
            spin(.05)
            assert a.tabs.index('current')==i
            node=a.tabs.winfo_children()[i]
            assert node.winfo_reqheight()<=node.winfo_height()+2,(i,node.winfo_reqheight(),node.winfo_height())
        from updates import Update
        available=Update('a'*40,{}, {},False)
        with patch('updates.check',return_value=available) as check_update, patch('updates.install') as install:
            a.updates.button.invoke()
            spin(.35)
            check_update.assert_called_once()
            assert a.updates.pending==available and not install.called
            a.build()
            a.updates.button.invoke()
            spin(.35)
            install.assert_called_once_with(available)
            assert a.updates.installed and a.updates.button.instate(['disabled'])
            node=a.tabs.winfo_children()[5]
            assert node.winfo_reqheight()<=node.winfo_height()+2,(node.winfo_reqheight(),node.winfo_height())
        a.nav[1].invoke()
        spin()
        options=next(w for w in a.tabs.winfo_children()[1].winfo_children() if w.winfo_class()=='TNotebook')
        for i in (1,0):
            options.select(i)
            spin()
            tab=options.winfo_children()[i]
            assert tab.winfo_height()+2>=tab.winfo_reqheight()
        for key,value in [('press_ms',90),('drag_px',11),('after_ms',220)]:
            a.vars[key].set(value)
            assert a.cfg[key]==value
        a.nav[0].invoke()
        a.vars['speed_x'].set(13)
        assert a.cfg['speed_y']==13
        a.vars['smooth'].set(118)
        assert a.cfg['smooth']==118
        a.change('classic',False)
        spin()
        a.change('classic',True)
        spin()
        a.mini()
        spin()
        a.show()
        a.bar()
        spin()
        a.tools['right'].invoke()
        assert a.cfg['dwell']
        a.tools['none'].invoke()
        a.toolbar.destroy()
        a.toolbar=None
        print('navigation, settings, mini, toolbar OK',flush=True)
        with patch('smartnav_usb.discover',side_effect=AssertionError('unwanted USB access')):
            a.select_device('pointer',remember=False)
            spin()
            assert a.device=='pointer'
            assert 'speed_x' not in a.vars and 'fine_gain' in a.vars
            assert a.mode_buttons['precision'].winfo_manager()
            assert a.mode_buttons['precision'].instate(['disabled'])
            def children(node):
                for child in node.winfo_children():
                    yield child
                    yield from children(child)
            assist=next(w for w in children(a.tabs) if w.winfo_class()=='TCheckbutton'
                        and str(w['variable'])==str(a.vars['pointer_assist']))
            assist.invoke()
            spin()
            assert a.cfg['pointer_assist'] and a.mode_buttons['precision'].instate(['!disabled'])
            a.vars['travel_gain'].set(190)
            assert a.cfg['travel_gain']==190
            assist.invoke()
            assert not a.cfg['pointer_assist']
            a.begin()
            spin(.3)
            assert a.source and a.frames>0 and a.control.dwell_action=='none'
            assert a.device_box.instate(['disabled'])
            assert a.toolbar is None
            a.bar()
            a.stop()
            a.toolbar.destroy()
            a.toolbar=None
            spin()
            a.select_device('usb',remember=False)
            spin()
            assert 'speed_x' in a.vars and 'fine_gain' not in a.vars
            assert a.cfg['speed_x']==13
        print('standalone system pointer OK',flush=True)
        if WIN:
            import tray
            import ctypes as c
            from ctypes import wintypes as w
            u=tray.U
            hwnd=u.GetAncestor(r.winfo_id(),2)
            tray_hwnd=a.tray.hwnd
            assert a.tray.ready
            class IconId(c.Structure):
                _fields_=[('size',w.DWORD),('window',w.HWND),('id',w.UINT),('guid',c.c_byte*16)]
            ident=IconId(c.sizeof(IconId),tray_hwnd,1)
            rect=w.RECT()
            def check_icon():
                res=tray.S.Shell_NotifyIconGetRect(c.byref(ident),c.byref(rect))
                print('Shell icon',res,rect.right-rect.left,rect.bottom-rect.top,flush=True)
                assert res>=0 and rect.right>rect.left
            check_icon()
            for hide,show in [(0x10,tray.CALLBACK),(0x112,tray.REOPEN)]:
                u.PostMessageW(hwnd,hide,0xf020 if hide==0x112 else 0,0)
                spin(.5)
                print(hex(hide),r.state(),bool(u.IsWindowVisible(hwnd)),flush=True)
                assert r.state()=='withdrawn' and not u.IsWindowVisible(hwnd)
                check_icon()
                u.PostMessageW(tray_hwnd,show,1,0x202)
                spin(.45)
                assert r.state()=='normal' and u.IsWindowVisible(hwnd)
            with patch.object(u,'TrackPopupMenu',return_value=4):
                u.PostMessageW(tray_hwnd,tray.CALLBACK,1,0x205)
                spin(.25)
                assert a.small and a.small.winfo_exists()
                a.show()
                spin()
            print('X, minimize, icon, reopen, menu OK',flush=True)
    finally:
        a.close()
    if WIN:
        assert not u.IsWindow(tray_hwnd)
    print('PASS',flush=True)


if __name__=='__main__':
    check()
