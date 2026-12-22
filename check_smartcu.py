"""Exercise device switching with isolated settings, no camera and no input hook."""
import os,sys,time,tempfile,tkinter as tk
from pathlib import Path
from unittest.mock import patch,Mock
from contextlib import ExitStack
import hugamus as h
import tray

def wait(check):
    last=time.monotonic()+5
    while not check():
        root.update()
        assert time.monotonic()<last,(app.nano_status.get(),app.smart_status.get())
        time.sleep(.01)
    root.update()

def simulate(*args):
    job=Mock()
    job.returncode=job.poll.return_value=0
    job.communicate.return_value=('100 0 0','')
    return job

def choose(name):
    app.device_box.current(list(app.options).index(name))
    app.device_box.event_generate('<<ComboboxSelected>>')
    root.update()
    wait(lambda:app.nano_job is None)
    assert app.device==name,(app.device,name)

def verify():
    global app,root
    with ExitStack() as stack:
        os.environ['HUGAMOUSE_INPUT']='usb'
        tmp=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        helper=tmp/'NanoMotion.exe'
        helper.touch()
        stack.enter_context(patch.object(h.nano_motion,'HELPER',helper))
        stack.enter_context(patch.object(tray,'Tray',side_effect=OSError))
        stack.enter_context(patch.object(h.profiles,'BASE',tmp))
        stack.enter_context(patch.object(h.profiles,'FILE',tmp/'profiles.json'))
        stack.enter_context(patch.object(h.nano_motion,'FILE',tmp/'nano-movement.json'))
        stack.enter_context(patch.object(h.nano_motion,'startup',return_value=False))
        command=stack.enter_context(patch.object(h.nano_motion,'command',side_effect=simulate))
        session=stack.enter_context(patch.object(h.nano_smart,'Session'))
        session.return_value.started=time.monotonic()
        session.return_value.ready.is_set.return_value=True
        session.return_value.proc.poll.return_value=None
        root=tk.Tk()
        root.withdraw()
        app=h.App(root)
        errors=[]
        root.report_callback_exception=lambda kind,value,tb:errors.append(value)
        try:
            root.update()
            assert 'ir' in app.vars
            app.tabs.select(4)
            choose('pointer')
            assert not command.called
            choose('nano')
            assert app.import_button is None
            assert not set(app.vars).intersection(('ir','threshold','min_area','max_area','override','key_move','start_center','classic','switch1','release_click'))
            assert not app.view.winfo_manager()
            assert not app.mode_buttons['center'].winfo_manager()
            assert not session.called and command.call_args.args==('read',)
            assert app.nano_gain.get()==100 and app.click_delay==150
            assert app.tabs.index('current')==4
            print('pages',[(p.winfo_reqwidth(),p.winfo_reqheight()) for p in app.tabs.winfo_children()])
            app.nano_gain.set(147)
            app.vars['nano_strength'].set(67)
            app.vars['click_delay'].set(185)
            app.nano_smart_button.invoke()
            wait(lambda:app.smart_status.get()==h.tr('Active'))
            command.assert_called_with('apply',147,0,0)
            session.assert_called_once_with(67,185,h.ScrollOptions())
            app.scroll_switch.invoke()
            app.vars['scroll_hold'].set(325)
            app.vars['scroll_speed'].set(8)
            app.axis_box.current(2)
            app.axis_box.event_generate('<<ComboboxSelected>>')
            root.update()
            assert app.scroll_options==h.ScrollOptions(True,325,8,2)
            wait(lambda: h.ScrollOptions.load(tmp)==app.scroll_options)
            session.return_value.update.assert_called_with(67,185,app.scroll_options)
            assert h.nano_motion.saved()==(147,0,0)
            assert h.nano_motion.smart_enabled()
            wait(lambda:(tmp/'smart-strength.txt').exists() and (tmp/'click-delay.txt').exists())
            assert (tmp/'smart-strength.txt').read_text()=='67'
            assert (tmp/'click-delay.txt').read_text()=='185'
            app.desktop_wait=True
            app.sync_smart()
            assert app.smart_session is None and app.smart_requested
            app.desktop_wait=False
            app.sync_smart()
            session.assert_called_with(67,185,app.scroll_options)
            assert session.call_count==2
            session.return_value.proc.poll.return_value=1
            app.sync_smart()
            assert app.smart_session is None and app.smart_requested
            session.return_value.proc.poll.return_value=None
            wait(lambda:app.smart_session is not None)
            assert session.call_count==3
            app.desktop_wait=True
            app.sync_smart()
            app.nano_smart_button.invoke()
            app.desktop_wait=False
            app.sync_smart()
            assert app.smart_session is None and not app.smart_requested
            assert not h.nano_motion.smart_enabled()
            app.begin()
            wait(lambda:app.nano_job is None)
            assert app.control.dwell_action=='none'
            app.change_input_button.invoke()
            choose('usb')
            assert 'ir' in app.vars and app.view.winfo_manager() and app.import_button
            choose('nano')
            assert app.nano_gain.get()==147
            assert not errors,errors
            print('Nano, camera, generic pointer, 147/67/185, off OK',flush=True)
        finally:
            app.close()
if __name__=='__main__':
    verify()
