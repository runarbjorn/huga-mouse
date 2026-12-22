"""Huga Mouse – control panel and frame pump. No input is injected in preview mode."""
from language import tr
from collections import ChainMap
import copy
import os
import queue
import sys
import subprocess
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
import profiles
import devices
import updates
import smartnav_usb
from motion import Controller, defaults, ACTIONS, KEYS, DesktopUnavailable

WIN = os.name=='nt'
if WIN:
    import windows as platform
    import nano_motion
    import nano_smart
    from nano_scroll import ScrollOptions
    from dataclasses import replace
else:
    import x11 as platform

from panel import Panel, CODES, LABEL, MINT, SUB, FIELD, FG, BG, PANEL


def input_samples(events):
    """Skip intermediate motion in a backlog, preserving each switch and marker edge."""
    last = pending = None
    while True:
        if pending is None:
            try:
                pending = events.get(timeout=.025)
            except queue.Empty:
                yield None
                continue
        stamp, frame = pending
        if isinstance(frame, Exception):
            yield pending
            return
        state = frame[0], len(frame[1])
        sample, pending = pending, None
        age = time.monotonic() - stamp
        if state == last and .025 < age <= .12:
            # Bound work even if a producer continually refills the queue.
            for _ in range(16):
                try:
                    following = events.get_nowait()
                except queue.Empty:
                    break
                entry = following[1]
                if isinstance(entry, Exception) or (entry[0], len(entry[1])) != state:
                    pending = following
                    break
                sample = following
        last = state
        yield sample


class App(Panel):
    def __init__(self, root, preview=False):
        self.root, self.preview = root, preview
        self.updates = updates.Controls(root)
        self.can_restore=WIN and platform.SN.is_file()
        legacy=self.can_restore and platform.SN.with_name('cameradll.dll').is_file() and platform.BRIDGE.is_file()
        self.options=devices.choices(legacy)
        self.device=devices.preferred(legacy)
        if WIN and '--login' not in sys.argv:
            try:
                preferred=(profiles.BASE/'input-device.txt').read_text().strip()
                if preferred in self.options:
                    self.device=preferred
            except OSError:
                pass
        self.login_enabled=tk.BooleanVar(value=False)
        self.login_message=tk.StringVar()
        self.login_checked=False
        self.nano_active=None
        root.title(tr('Huga Mouse'))
        self.tray=None
        self.was_zoomed=False
        self.mouse = platform.Mouse()
        self.name, self.profiles = profiles.read()
        self.cfg = self.profiles[self.name]
        self.control = self.make_controller(preview)
        self.source = self.toolbar = None
        self.nano_job=None
        self.nano_job_action=None
        self.nano_values=None
        self.nano_status=tk.StringVar()
        self.smart_session=None
        self.smart_requested=False
        self.smart_retry_at=0.
        self.smart_retry_delay=1
        self.smart_strength=30
        self.smart_sent=None
        self.click_delay=150
        self.delay_sent=None
        self.scroll_options=ScrollOptions.load(profiles.BASE) if WIN else None
        self.scroll_sent=None
        self.scroll_timer=None
        self.restore_attempts=0
        self.smart_status=tk.StringVar(value=tr('Off'))
        self.smart_pending=False
        if WIN:
            try:
                delay=int((profiles.BASE/'click-delay.txt').read_text())
                if 0<=delay<=500:
                    self.click_delay=delay
            except (OSError,ValueError):
                pass
            try:
                strength=int((profiles.BASE/'smart-strength.txt').read_text())
                if 10<=strength<=120:
                    self.smart_strength=strength
            except (OSError,ValueError):
                pass
        self.target = None
        self.trial = False
        self.dots = []
        self.input_lock = threading.RLock()
        self.worker = None
        self.input_error = None
        self.switch_events = queue.SimpleQueue()
        self.return_to_vendor = self.closed = self.busy = False
        self.retry_id=None
        self.retry_delay=1
        self.desktop_wait=False
        self.recover=False
        self.resume_paused=False
        self.frames = self.fps = self.draw_time = self.key_time = self.last_data = 0
        self.epoch = time.monotonic()
        self.info = tk.StringVar(value=tr('Ready'))
        self.note = tk.StringVar()
        self.status = tk.StringVar()
        self.profile = tk.StringVar(value=self.name)
        self.vars = {}
        self.init_panel()
        if WIN and not preview:
            try:
                from tray import Tray
                self.tray=Tray(self.can_restore and self.device=='legacy')
            except OSError:
                self.tray=None
        self.select_device(self.device,remember=False)
        if (WIN and not preview and 'HUGAMOUSE_INPUT' not in os.environ and
                not (profiles.BASE/'input-device.txt').is_file() and '--start' not in sys.argv):
            self.tabs.select(4)
        root.protocol('WM_DELETE_WINDOW',self.hide if WIN and not preview else self.close)
        root.bind('<Unmap>',self.on_minimize,add=True)
        root.bind('<Configure>',self.track_state,add=True)
        root.report_callback_exception = self.error
        root.after(10,self.tick)
        if preview:
            self.info.set(tr('Preview'))
            self.start.state(['disabled'])
            self.try_button.state(['disabled'])
        if WIN:
            platform.c.windll.winmm.timeBeginPeriod(1)

    def make_controller(self,test):
        # Nano already applies gain through SmartCU/Raw Accel. Keep the shared
        # profile live for dwell and shortcuts without applying pointer gain twice.
        cfg=ChainMap({'pointer_assist':False},self.cfg) if self.device=='nano' else self.cfg
        return Controller(self.mouse,cfg,test=test)

    def track_state(self,event):
        if event.widget is self.root and WIN and not self.closed:
            state=self.root.state()
            if state in ('normal','zoomed'):
                self.was_zoomed=state=='zoomed'

    def on_minimize(self,event):
        if event.widget is self.root and self.tray and not self.closed:
            self.root.after_idle(self.hide_iconic)

    def hide_iconic(self):
        if not self.closed and self.root.state()=='iconic' and self.tray and self.tray.ready:
            self.root.withdraw()

    def hide(self):
        if self.preview:
            return self.close()
        if self.tray and self.tray.ready:
            self.root.withdraw()
        else:
            self.root.iconify()

    def show(self):
        if getattr(self,'small',None):
            self.small.destroy()
            self.small=None
        zoomed=self.was_zoomed
        self.root.deiconify()
        if WIN and zoomed:
            self.root.state('zoomed')
        self.root.lift()
        self.root.focus_force()

    def select_device(self,choice,remember=True):
        if self.source or choice not in self.options:
            return
        rebuild=self.device!=choice
        if rebuild and self.nano_job and self.nano_job_action!='read':
            self.device_box.set(self.options[self.device])
            return
        if rebuild and remember and WIN and not self.preview:
            try:
                profiles.BASE.mkdir(parents=True,exist_ok=True)
                (profiles.BASE/'input-device.txt').write_text(choice)
            except OSError as error:
                self.nano_status.set(str(error))
        if choice!='nano':
            self.stop_smart()
        if rebuild:
            self.cancel_retry()
        self.device=choice
        self.last_points=self.last_display=None
        self.control.reset()
        if self.tray:
            self.tray.can_restore=self.can_restore and choice=='legacy'
            self.tray.pointer_only=choice in ('nano','pointer')
        self.root.title(tr('Huga Mouse')+'   •   '+self.options[choice])
        self.note.set({
            'legacy':tr('Select “Take over from SmartNAV” to start tracking.'),
            'usb':tr('Direct USB is experimental. Select Devices to import firmware or change the input.'),
            'nano':tr('Adjust the speed and SmartCU strength under Movement. Click assistance is under Clicks.'),
            'pointer':tr('Your device moves the pointer. Select an action on the dwell toolbar to enable automatic clicks.'),
        }[choice])
        if rebuild:
            self.build()
        self.update_runbox()

    def import_firmware(self):
        if self.source or self.device!='usb':
            return
        path=filedialog.askopenfilename(title=tr('Import firmware'),filetypes=[('SmartNav 4','*.fw *.dll')])
        if path:
            try:
                smartnav_usb.install_firmware(path)
                self.note.set(tr('SmartNav 4 firmware verified and saved locally.'))
            except (ValueError,OSError) as exc:
                self.note.set(tr('Import failed. ')+str(exc))

    def service_tray(self):
        if not self.tray:
            return
        self.tray.update(bool(self.source) and not self.trial,self.control.paused,self.info.get())
        if not self.tray.ready and self.root.state()=='withdrawn' and not getattr(self,'small',None):
            self.show()
        while self.tray.pending:
            cmd=self.tray.pending.popleft()
            if cmd=='show':
                self.show()
            elif cmd=='mini':
                self.mini()
            elif cmd in ('pause','center'):
                self.toggle(cmd)
            elif cmd in ('restore','exit'):
                self.close(cmd=='restore')
                return

    def build(self):
        self.busy=True
        self.vars={}
        old = self.tabs.index('current') if self.tabs.tabs() else 0
        for page in self.tabs.winfo_children():
            page.destroy()
        self.page(tr('Movement'))
        if self.device in ('pointer','nano'):
            self.build_pointer_movement()
        else:
            self.build_camera_movement()
        self.page(tr('Clicks'))
        self.build_clicks_and_settings()
        self.tabs.select(old)
        self.busy=False

    def build_pointer_movement(self):
        if self.device!='nano':
            self.section(tr('Speed and precision'))
            self.check('pointer_assist',tr('Adjust system pointer movement'))
            self.slider('fine_gain',tr('Small movements'),20,100,' %')
            self.slider('travel_gain',tr('Fast movements'),100,300,' %')
            self.slider('travel_speed',tr('Full speed at'),300,2400,' px/s')
            self.section(tr('System pointer'))
            self.help(tr('Applies to all mice on this desktop. Move slowly for fine control and faster to cross the screen. Pause returns to unmodified movement.'))
            self.help(tr('Precision mode keeps the lower speed even during large movements. Your mouse still controls its own switches.'))
            return
        if not nano_motion.HELPER.is_file():
            self.section('HeadMouse Nano')
            self.help(tr('Install the optional Windows Nano component and Raw Accel driver. See the setup guide.'))
            return
        self.section(tr('SmartCU filter'))
        row=self.row()
        self.nano_smart_button=self.button(row,'',self.toggle_smart)
        self.nano_smart_button.pack(side='left',fill='x',expand=True)
        self.text(row,'',15,True,MINT,textvariable=self.smart_status).pack(side='right',padx=self.px(12))
        self.slider('nano_strength',tr('SmartCU strength'),10,120,initial=self.smart_strength,
                    on_change=self.set_smart_strength)
        self.help(tr('SmartCU applies the selected speed, turns off Raw Accel smoothing and affects all mice. Windows handles screen edges.'))
        self.section('HeadMouse Nano')
        gain, smoothing, jitter=self.nano_values or nano_motion.saved() or (100,0,0)
        self.slider('nano_gain',tr('Speed'),50,300,'%',initial=gain,on_change=self.speed_changed)
        self.nano_gain=self.vars['nano_gain']
        self.nano_smoothing=tk.StringVar(value=str(smoothing))
        self.nano_jitter=tk.StringVar(value=str(jitter))
        self.nano_raw_fields=[]
        for label,var,lo,hi,step in [
                (tr('Raw Accel smoothing (ms)'),self.nano_smoothing,0,100,5),
                (tr('Small movement damping (%)'),self.nano_jitter,0,80,5)]:
            row=self.row()
            self.text(row,label).pack(side='left')
            spin=ttk.Spinbox(row,from_=lo,to=hi,increment=step,textvariable=var,width=7,style='Nano.TSpinbox')
            spin.pack(side='right')
            self.nano_raw_fields.append(spin)
        row=self.row()
        self.nano_apply_button=self.button(row,tr('Apply movement settings'),self.apply_nano,
                                           style='Main.TButton')
        self.nano_apply_button.pack(side='left')
        self.nano_reset_button=self.button(row,tr('Use Windows movement'),lambda:self.run_nano('off'))
        self.nano_reset_button.pack(side='left',padx=self.px(6))
        self.text(self.tab,'',13,False,SUB,textvariable=self.nano_status,
                  wraplength=self.px(440),justify='left').pack(anchor='w',pady=self.px(4))
        self.update_nano_buttons()
        if not self.preview and self.nano_values is None and self.nano_job is None:
            self.run_nano('read')

    def speed_changed(self,value):
        if not self.nano_values or self.nano_values[0]!=value:
            self.nano_status.set(tr('Select Apply and save to change the speed.'))

    def update_nano_buttons(self):
        if self.device=='nano' and hasattr(self,'nano_apply_button') and self.nano_apply_button.winfo_exists():
            state=['disabled'] if self.preview or self.nano_job else ['!disabled']
            self.nano_apply_button.state(state)
            self.nano_reset_button.state(state)
            on=self.smart_requested
            self.nano_smart_button.configure(text=tr('Turn off SmartCU') if on else tr('Turn on SmartCU'),
                                             style='Selected.TButton' if on else 'Main.TButton')
            self.nano_smart_button.state(['!disabled'] if on else state)
            for spin in self.nano_raw_fields:
                spin.state(['disabled'] if on or self.preview else ['!disabled'])

    def set_smart_strength(self,value):
        self.smart_strength=value
        self.sync_smart()
        if getattr(self,'strength_timer',None):
            self.root.after_cancel(self.strength_timer)
        self.strength_timer=self.root.after(350,self.save_smart_strength)

    def set_click_delay(self,value):
        self.click_delay=value
        self.sync_smart()
        if getattr(self,'delay_timer',None):
            self.root.after_cancel(self.delay_timer)
        self.delay_timer=self.root.after(350,self.save_click_delay)

    def save_click_delay(self):
        self.delay_timer=None
        try:
            profiles.BASE.mkdir(parents=True,exist_ok=True)
            (profiles.BASE/'click-delay.txt').write_text(str(self.click_delay))
        except OSError as error:
            self.note.set(str(error))

    def save_smart_strength(self):
        self.strength_timer=None
        try:
            profiles.BASE.mkdir(parents=True,exist_ok=True)
            (profiles.BASE/'smart-strength.txt').write_text(str(self.smart_strength))
        except OSError as error:
            self.nano_status.set(str(error))

    def stop_smart(self):
        self.restore_attempts=0
        self.smart_pending=False
        self.smart_requested=False
        self.smart_retry_at=0.
        self.smart_retry_delay=1
        session,self.smart_session=self.smart_session,None
        if session:
            session.close()
        self.smart_status.set(tr('Off'))
        self.update_nano_buttons()

    def toggle_smart(self):
        self.restore_attempts=0
        if self.smart_requested:
            self.stop_smart()
            try:
                nano_motion.remember_smart(False)
            except OSError as error:
                self.nano_status.set(str(error))
        elif not self.preview and not self.nano_job and self.device=='nano':
            self.smart_pending=True
            self.run_nano('apply',self.nano_gain.get(),0,0)

    def start_smart(self,active):
        if self.preview or self.smart_requested or self.device!='nano':
            return
        if active[1:]!=(0,0):
            self.nano_status.set(tr('Set Raw Accel smoothing and damping to zero and apply first.'))
            return
        self.nano_smoothing.set('0')
        self.nano_jitter.set('0')
        self.nano_gain.set(active[0])
        self.nano_values=active
        self.smart_requested=True
        self.sync_smart()
        self.update_nano_buttons()

    def open_smart_session(self):
        self.smart_sent=0 if self.control.paused else self.smart_strength
        self.delay_sent=self.click_delay
        self.scroll_sent=self.scroll_options
        self.smart_session=nano_smart.Session(self.smart_sent,self.delay_sent,self.scroll_sent)
        self.smart_status.set(tr('Starting…'))

    def sync_smart(self):
        if not self.smart_requested:
            return
        now=time.monotonic()
        session=self.smart_session
        if self.desktop_wait:
            # Discard the old hook and pending gestures across desktop switches.
            if session is not None:
                session.close()
                self.smart_session=None
            self.smart_retry_at=0.
            if self.smart_status.get()!=tr('Waiting for desktop'):
                self.smart_status.set(tr('Waiting for desktop'))
            return
        try:
            if session is None:
                if now>=self.smart_retry_at:
                    self.open_smart_session()
                return
            if session.proc.poll() is not None or (not session.ready.is_set() and now-session.started>4):
                raise OSError('SmartCU worker unavailable')
            strength=0 if self.control.paused else self.smart_strength
            if (strength,self.click_delay,self.scroll_options)!=(self.smart_sent,self.delay_sent,self.scroll_sent):
                session.update(strength,self.click_delay,self.scroll_options)
                self.scroll_sent=self.scroll_options
                self.smart_sent=strength
                self.delay_sent=self.click_delay
            if session.ready.is_set():
                if now-session.started>=10:
                    self.smart_retry_delay=1
                state=tr('Active') if strength else tr('Paused')
                if self.smart_status.get()!=state:
                    self.smart_status.set(state)
        except OSError:
            if session is not None:
                session.close()
            self.smart_session=None
            self.smart_retry_at=now+self.smart_retry_delay
            self.smart_retry_delay=min(15,self.smart_retry_delay*2)
            self.smart_status.set(tr('Reconnecting SmartCU…'))

    def apply_nano(self):
        self.restore_attempts=0
        try:
            gain=int(self.nano_gain.get())
            smoothing=int(self.nano_smoothing.get())
            jitter=int(self.nano_jitter.get())
            if not 50<=gain<=300 or not 0<=smoothing<=100 or not 0<=jitter<=80:
                raise ValueError
        except ValueError:
            self.nano_status.set(tr('Check the speed and smoothing values.'))
            return
        self.run_nano('apply',gain,smoothing,jitter)

    def login(self):
        if self.device!='nano' or self.preview or not WIN:
            return
        self.begin()
        self.restore_attempts=10
        self.restore_login()

    def change_input(self):
        self.stop_smart()
        self.stop()
        self.start.state(['!disabled'])
        self.info.set(tr('Ready'))
        self.update_runbox()
        self.device_box.focus_set()

    def restore_login(self):
        if not self.restore_attempts or self.closed or self.device!='nano' or not self.source:
            return
        if self.nano_job:
            self.root.after(150,self.restore_login)
            return
        values=nano_motion.saved()
        if values is None:
            self.restore_attempts=0
            return
        self.restore_attempts-=1
        self.run_nano('login',*values)

    def run_nano(self,action,*values):
        if self.preview or not WIN or self.device!='nano' or not nano_motion.HELPER.is_file():
            return
        if self.nano_job:
            return
        if action not in ('read','apply','off','login'):
            raise ValueError(action)
        if action=='off':
            self.stop_smart()
        try:
            self.nano_job=nano_motion.command('apply' if action=='login' else action,*values)
        except OSError as error:
            self.smart_pending=False
            self.nano_status.set(str(error))
            return
        self.nano_job_action=action
        self.update_nano_buttons()
        self.root.after(50,lambda:self.finish_nano(action,values,time.monotonic()+8))

    def finish_nano(self,action,values,deadline):
        job=self.nano_job
        if job.poll() is None and time.monotonic()<deadline:
            self.root.after(50,lambda:self.finish_nano(action,values,deadline))
            return
        self.nano_job=None
        self.nano_job_action=None
        request=self.smart_pending
        self.smart_pending=False
        self.update_nano_buttons()
        try:
            if job.poll() is None:
                job.kill()
                job.communicate()
                raise OSError(tr('Could not apply HeadMouse Nano settings.'))
            output=nano_motion.result(job)
            if action=='login':
                self.restore_attempts=0
            if action=='read':
                active=tuple(map(int,output.split()))
                self.nano_active=active
                self.nano_values=active if self.smart_requested or request else nano_motion.saved() or active
                if self.nano_values!=active:
                    self.nano_status.set(tr('Saved values are inactive. Current speed: %d%%.') % active[0])
                elif active==(100,0,0):
                    self.nano_status.set(tr('Windows movement is active.'))
                else:
                    self.nano_status.set(tr('HeadMouse Nano settings applied.'))
            elif action=='off':
                nano_motion.remember_smart(False)
                self.nano_values=None
                nano_motion.FILE.unlink(missing_ok=True)
                self.nano_status.set(tr('Windows movement is active.'))
                self.run_nano('read')
                return
            else:
                self.nano_values=self.nano_active=values
                if action=='apply':
                    nano_motion.save(*values)
                self.nano_status.set(tr('HeadMouse Nano settings applied.'))
            if self.device=='nano' and self.nano_apply_button.winfo_exists():
                gain,smoothing,jitter=self.nano_values
                self.nano_gain.set(gain)
                self.nano_smoothing.set(str(smoothing))
                self.nano_jitter.set(str(jitter))
                if request:
                    self.start_smart(self.nano_values)
                    nano_motion.remember_smart(True)
                elif action=='login' and values[1:]==(0,0) and nano_motion.smart_enabled():
                    self.start_smart(values)
        except (OSError,ValueError,subprocess.SubprocessError) as error:
            self.nano_status.set(str(error))
            if action=='login':
                if self.restore_attempts:
                    self.root.after(3000,self.restore_login)
                else:
                    self.show()

    def build_camera_movement(self):
        classic=self.cfg['classic']
        self.section(tr('Speed and smoothing'))
        self.check('classic',tr('Use SmartNAV 3.3 movement'))
        self.slider('speed_x',tr('Horizontal speed'),1,20 if classic else 80)
        self.slider('speed_y',tr('Vertical speed'),1,20 if classic else 80)
        self.check('linked',tr('Link horizontal and vertical speed'))
        self.slider('smooth',tr('Smoothing'),10 if classic else 0,120 if classic else 300)
        if not classic:
            self.slider('dead',tr('Jitter filter'),0,60)
            self.slider('accelerate',tr('Acceleration'),0,100,' %')
        self.section(tr('Direction and positioning'))
        row=self.row()
        self.check('invert_x',tr('Invert X'),row)
        self.check('invert_y',tr('Invert Y'),row)
        row=self.row()
        ttk.Label(row,text=tr('Camera rotation')).pack(side='left')
        self.combo(row,{i:str(i)+'°' for i in range(0,360,90)},self.cfg['rotation'],lambda v:self.change('rotation',v),7)
        self.check('absolute',tr('Absolute positioning'))
        self.help(tr('With absolute positioning off, movement starts at the current pointer location. Select “Center pointer” to reset the center.'))

    def build_dwell(self,heading=True):
        if heading:
            self.section(tr('Dwell clicks'))
        self.check('dwell',tr('Click automatically when the pointer stops'))
        self.slider('delay',tr('Dwell time'),350,4000,' ms')
        self.slider('radius',tr('Movement tolerance'),2,80,' px')
        self.check('sound',tr('Play a sound on dwell click'))
        self.help(tr('Choose an action on the dwell toolbar. To drag, dwell once to pick up and again to drop. Pause releases held buttons.'))

    def set_scroll_option(self,key,value):
        self.scroll_options=replace(self.scroll_options,**{key:value})
        self.sync_smart()
        if self.scroll_timer:
            self.root.after_cancel(self.scroll_timer)
        self.scroll_timer=self.root.after(250,self.save_scroll_options)

    def save_scroll_options(self):
        self.scroll_timer=None
        try:
            self.scroll_options.save(profiles.BASE)
        except OSError as error:
            self.note.set(str(error))

    def build_hold_scroll(self):
        cfg=self.scroll_options
        self.section(tr('Hold to scroll'))
        def switch(row,key,label):
            v=self.vars['scroll_'+key]=tk.BooleanVar(value=getattr(cfg,key))
            b=ttk.Checkbutton(row,text=tr(label)+'   ',variable=v,
                              command=lambda:self.set_scroll_option(key,v.get()))
            b.pack(side='left',expand=True,fill='x',padx=self.px(3))
            return b
        self.scroll_switch=switch(self.row(),'enabled','Hold the right button to scroll')
        self.slider('scroll_hold',tr('Hold time'),100,1000,' ms',initial=cfg.hold_ms,
                    on_change=lambda v:self.set_scroll_option('hold_ms',v))
        self.slider('scroll_speed',tr('Scroll sensitivity'),1,10,initial=cfg.sensitivity,
                    on_change=lambda v:self.set_scroll_option('sensitivity',v))
        row=self.row()
        self.text(row,tr('Direction')).pack(side='left')
        self.axis_box=self.combo(row,{0:tr('Both axes'),1:tr('Vertical only'),2:tr('Horizontal only')},
                                 cfg.axes,lambda v:self.set_scroll_option('axes',v),21)
        row=self.row()
        switch(row,'reverse_y','Reverse up/down')
        switch(row,'reverse_x','Reverse left/right')
        self.help(tr('With SmartCU on, tap for a right click. Hold and move to scroll. Release to stop. Dwell settings are under Behavior.'))

    def build_clicks_and_settings(self):
        classic=self.cfg['classic']
        if WIN and self.device=='nano' and nano_motion.HELPER.is_file():
            self.section(tr('Click assistance'))
            self.slider('click_delay',tr('Delay before dragging'),0,500,' ms',
                        initial=self.click_delay,on_change=self.set_click_delay)
            self.help(tr('SmartCU holds the pointer steady at the start of a left click. Hold longer to drag. Set to 0 to disable.'))
        elif self.device not in ('pointer','nano'):
            self.section(tr('Switches and clicks'))
            for n in ('1','2'):
                row = self.row()
                ttk.Label(row,text=tr('Switch ')+n,width=9).pack(side='left')
                self.combo(row,{k:LABEL[k] for k in ACTIONS},self.cfg['switch'+n],lambda v,i=n:self.change('switch'+i,v))
                self.check('sticky'+n,tr('Toggle'),row)
            self.check('release_click',tr('Click on release'))
        ttk.Button(self.row(),text=tr('Test clicks on a blue screen · 25 s'),command=self.click_test).pack(anchor='w')
        if self.device=='nano' and nano_motion.HELPER.is_file():
            self.build_hold_scroll()
        elif self.device in ('pointer','nano'):
            self.build_dwell()
        else:
            options=ttk.Notebook(self.page_frame,style='Click.TNotebook')
            options.pack(fill='x')
            for title in ('Click assist','Dwell clicks'):
                options.add(ttk.Frame(options,style='Body.TFrame'),text=tr(title),padding=self.px(4))
            self.tab=self.card(options.winfo_children()[0],15)
            self.check('assist',tr('Enable click assist'))
            self.slider('press_ms',tr('Hold still on press'),0,500,' ms')
            self.slider('drag_px',tr('Drag tolerance'),0,30,' px')
            self.slider('after_ms',tr('Hold still after click'),0,500,' ms')
            self.help(tr('Hold the left switch, then move beyond the tolerance to drag.'))
            self.tab=self.card(options.winfo_children()[1],15)
            self.build_dwell(heading=False)
        self.page(tr('Shortcuts'))
        self.section(tr('Keyboard'))
        for i,key in enumerate(KEYS):
            if self.device=='nano' and key!='pause':
                continue
            if self.device=='pointer' and key not in ('pause','precision'):
                continue
            row=self.row()
            ttk.Label(row,text=LABEL[key],width=15).pack(side='left')
            self.combo(row,CODES,self.cfg['hotkeys'][i],lambda v,j=i:self.binding(j,v))
            v=tk.BooleanVar(value=self.cfg['sticky'][i])
            ttk.Checkbutton(row,text=tr('Toggle'),variable=v,command=lambda j=i,var=v:self.binding(j,var.get(),True)).pack(side='left')
        self.help(tr('Toggle switches the action on or off with each press. Otherwise, hold the key down. Other apps may also receive these keys.'))
        self.page(tr('Behavior'))
        if self.device=='nano' and nano_motion.HELPER.is_file():
            self.build_dwell()
        self.section(tr('Automatic pauses'))
        if self.device in ('pointer','nano'):
            self.slider('typing',tr('Pause dwell after typing'),0,2500,' ms')
        else:
            self.slider('override',tr('After using another mouse'),0,4000,' ms')
            self.slider('typing',tr('After typing'),0,2500,' ms')
            self.section(tr('Activation'))
            self.check('key_move',tr('Move only while the center key is active'))
            self.check('start_center',tr('Start at the screen center'))
            if WIN and not classic:
                self.check('gravity',tr('Snap to standard Windows buttons'))
                self.slider('snap',tr('Snap delay'),0,1200,' ms')
                self.slider('stick',tr('Hold on button'),0,1500,' ms')
            self.help(tr('If the marker disappears, dwell clicks and dragging stop. Huga Mouse resets the reference point when tracking resumes.'))
        self.page(tr('Devices'))
        self.section(tr('Input device'))
        self.device_box=self.combo(self.row(),self.options,self.device,self.select_device,32)
        self.change_input_button=self.button(self.tab,tr('Stop to change device'),self.change_input) if self.device in ('nano','pointer') else None
        self.import_button=None
        if self.device=='nano':
            self.section('HeadMouse Nano · SmartCU')
            self.help(tr('Adjust the speed and SmartCU strength under Movement. Click assistance is under Clicks.'))
            row=self.row()
            self.button(row,tr('Movement'),lambda:self.tabs.select(0)).pack(side='left')
            self.button(row,tr('Clicks'),lambda:self.tabs.select(1)).pack(side='left',padx=self.px(8))
            if nano_motion.HELPER.is_file() and not getattr(sys,'frozen',False):
                self.login_toggle=ttk.Checkbutton(self.row(),text=tr('Start at Windows sign-in'),
                    variable=self.login_enabled,command=self.toggle_login)
                self.login_toggle.pack(fill='x')
                self.text(self.tab,'',13,False,SUB,textvariable=self.login_message,wraplength=self.px(405),justify='left').pack(anchor='w')
                self.help(tr('Apply and save the speed first. Sign-in restores saved Nano settings.'))
                if self.preview:
                    self.login_toggle.state(['disabled'])
                elif not self.login_checked:
                    self.login_checked=True
                    self.check_login()
            elif not nano_motion.HELPER.is_file():
                self.help(tr('Install the optional Windows Nano component and Raw Accel driver. See the setup guide.'))
        elif self.device=='pointer':
            self.help(tr('Adjust your pointer speed in system settings.'))
        else:
            self.import_button=self.button(self.row(),tr('Import firmware'),self.import_firmware)
            self.import_button.pack(anchor='w')
            self.section(tr('Lighting and sensitivity'))
            self.check('ir',tr('Infrared illumination'))
            self.slider('threshold',tr('Light threshold'),30,253)
            self.slider('min_area',tr('Minimum dot size'),1,100)
            self.slider('max_area',tr('Maximum dot size'),100,4000)
            self.help(tr('A green dot in the camera panel is within the size limits. Lower the light threshold if the marker is hard to detect. No photos are saved.'))
        self.run_state=None
        self.update_runbox()
        self.page(tr('Settings'))
        self.section(tr('Profiles'))
        row=self.row()
        self.button(row,tr('New profile'),self.new,'plus').pack(side='left')
        self.button(row,tr('Reset to defaults'),self.reset,'back').pack(side='left',padx=10)
        for name,fn in [(tr('Import SmartNAV XML'),self.xml),(tr('Delete current profile'),self.delete)]:
            if self.device in ('pointer','nano') and fn==self.xml:
                continue
            ttk.Button(self.row(),text=name,command=fn).pack(anchor='w')
        if self.device in ('pointer','nano'):
            self.help(tr('Profiles store dwell settings and shortcuts. Nano movement and click assistance are saved separately.'))
        else:
            self.help(tr('Changes take effect immediately. Save your profile to keep them for next time. Your SmartNAV files stay unchanged.'))
        self.help(tr('Settings file · ')+str(profiles.FILE))
        self.section(tr('Huga Mouse'))
        if WIN:
            self.help(tr('Minimize or close to hide the window in the system tray. Click the tray icon or launch HugaMouse.exe to reopen it.'))
        row=self.row()
        self.updates.build(self,row)
        self.button(row,tr('Quit Huga Mouse'),self.close,'exit').pack(side='right')

    def check_login(self):
        try:
            self.login_enabled.set(nano_motion.startup())
            self.login_message.set('')
        except OSError as error:
            self.login_message.set(str(error))
            self.login_toggle.state(['disabled'])

    def toggle_login(self):
        enabled=self.login_enabled.get()
        try:
            if enabled and not nano_motion.saved():
                raise OSError(tr('Apply and save your speed under Movement first.'))
            nano_motion.startup('on' if enabled else 'off')
            self.login_message.set('')
        except OSError as error:
            self.login_enabled.set(not enabled)
            self.login_message.set(str(error))

    def binding(self,i,value,sticky=False):
        if not sticky and value and value in self.cfg['hotkeys'] and self.cfg['hotkeys'][i]!=value:
            self.note.set(tr('That key is already in use.'))
            self.build()
            return
        with self.input_lock:
            self.control.release()
            self.cfg['sticky' if sticky else 'hotkeys'][i]=value
            self.control.previous_keys=None

    def change(self,key,value):
        self.cfg[key]=value
        if self.device in ('pointer','nano') and key=='dwell':
            with self.input_lock:
                self.control.dwell_action='left' if value else 'none'
        if key=='pointer_assist':
            self.last_display=None
            self.control.precision=False
            self.run_state=None
            self.update_runbox()
        if key=='classic':
            if value:
                self.cfg.update(speed_x=min(20,self.cfg['speed_x']),speed_y=min(20,self.cfg['speed_y']),
                                smooth=max(10,min(120,self.cfg['smooth'])))
            self.build()
        if key in ('speed_x','speed_y','linked') and self.cfg['linked']:
            other = 'speed_x' if key=='speed_y' else 'speed_y'
            self.busy=True
            self.cfg[other]=self.cfg['speed_y' if key=='speed_y' else 'speed_x']
            self.vars[other].set(self.cfg[other])
            self.busy=False
        if key in ('ir','threshold'):
            self.camera_settings()
        if key=='dwell' and value and not self.toolbar:
            self.bar()
        with self.input_lock:
            self.control.release()
            self.control.last_switch=None

    def camera_settings(self):
        if self.source:
            self.source.command('on' if self.cfg['ir'] else 'off')
            self.source.command(self.cfg['threshold'])

    def load(self,name):
        with self.input_lock:
            self.control.release()
            self.cfg = self.profiles[name]
            self.control=self.make_controller(self.preview or self.trial)
            if self.device in ('pointer','nano'):
                self.control.dwell_action='none'
        self.name=name
        self.profile.set(name)
        self.choose.configure(values=list(self.profiles))
        self.camera_settings()
        self.build()

    def new(self,values=None):
        name=simpledialog.askstring(tr('New profile'),tr('Profile name'),parent=self.root)
        if name and name.strip() and name.strip() not in self.profiles:
            self.profiles[name.strip()]=copy.deepcopy(values or self.cfg)
            self.load(name.strip())
            self.save()

    def save(self):
        if not self.preview:
            profiles.save(self.name,self.profiles)
        self.note.set(tr('Saved  ·  ')+self.name if not self.preview else tr('Preview'))

    def reset(self):
        self.profiles[self.name]=defaults()
        self.load(self.name)

    def delete(self):
        if len(self.profiles)>1 and messagebox.askyesno(tr('Delete profile'),tr('Delete “')+self.name+'“?'):
            del self.profiles[self.name]
            self.load(next(iter(self.profiles)))
            self.save()

    def xml(self):
        path=filedialog.askopenfilename(filetypes=[('SmartNAV','*.xml')],
            initialdir=str(platform.SN.parent/'Profiles') if self.can_restore else None)
        if path:
            try:
                self.new(profiles.import_xml(path))
            except (ValueError,OSError,profiles.ET.ParseError) as err:
                self.note.set(tr('Import failed. ')+str(err))

    def toggle(self,key):
        if self.device=='nano' and key!='pause':
            return
        if self.device=='pointer' and key!='pause' and not (key=='precision' and self.cfg['pointer_assist']):
            return
        if (self.source or self.smart_requested) and not self.preview and not self.trial:
            with self.input_lock:
                if key=='center':
                    self.control.center()
                else:
                    self.control.action(key,True,time.monotonic(),'ui'+key,True)

    def mini(self):
        if getattr(self,'small',None):
            self.small.lift()
            return
        self.small = top = tk.Toplevel(self.root)
        top.title(tr('Huga Mouse'))
        top.configure(bg=PANEL)
        top.attributes('-topmost',True)
        top.protocol('WM_DELETE_WINDOW',self.show)
        wrap=ttk.Frame(top,padding=self.px(9))
        wrap.pack()
        self.text(wrap,'',14,True,MINT,textvariable=self.info,image=self.art['radiomint'],
                  compound='left').pack(side='left',padx=self.px(10))
        self.compact={}
        for k in ('pause','center','precision','scroll'):
            if self.device=='nano' and k!='pause':
                continue
            if self.device=='pointer' and k!='pause' and not (k=='precision' and self.cfg['pointer_assist']):
                continue
            btn=self.button(wrap,LABEL[k],lambda key=k:self.toggle(key),k)
            btn.pack(side='left',padx=3)
            self.compact[k]=btn
        self.button(wrap,tr('Settings'),self.show,'settings','Main.TButton','dark').pack(side='left',padx=3)
        self.root.withdraw()

    def bar(self):
        if self.toolbar:
            self.toolbar.lift()
            return
        self.toolbar = top = tk.Toplevel(self.root)
        top.title(tr('Huga Mouse   •   Dwell clicks'))
        top.configure(bg=PANEL)
        top.attributes('-topmost',True)
        wrap=ttk.Frame(top,padding=self.px(9))
        wrap.pack()
        def hide():
            self.toolbar=None
            top.destroy()
            self.vars['dwell'].set(False)
            self.change('dwell',False)
        top.protocol('WM_DELETE_WINDOW',hide)
        def select(key):
            with self.input_lock:
                self.control.release()
                self.control.dwell_action=key
                self.cfg['dwell']=key!='none'
            self.vars['dwell'].set(self.cfg['dwell'])
        self.tools={}
        for key in ('none','left','double','drag','right','middle'):
            b=self.button(wrap,LABEL[key],lambda k=key:select(k))
            b.pack(side='left',padx=3)
            self.tools[key]=b

    def click_test(self):
        if self.preview or self.trial or self.target:
            return
        from click_test import Target
        self.already_running=bool(self.source)
        # Do not process switches between starting the camera and installing the test guard.
        with self.input_lock:
            if not self.source:
                self.begin()
            if self.source:
                target=Target(self)
                handle=target.canvas.winfo_id()
                self.control.release()
                self.switch_events=queue.SimpleQueue()
                self.target=target
                if WIN:
                    self.mouse.test_canvas=handle

    def end_target(self):
        if self.target:
            with self.input_lock:
                target,self.target=self.target,None
                if WIN:
                    self.mouse.test_canvas=None
                while not self.switch_events.empty():
                    target.sample(self.switch_events.get())
            self.note.set(target.close())

    def finish_click_test(self):
        with self.input_lock:
            self.control.release()
        if not self.already_running:
            self.stop()
            self.start.state(['!disabled'])
            self.try_button.state(['!disabled'])
            self.info.set(tr('Click test complete'))
            self.dots=[]
        else:
            self.end_target()

    def cancel_retry(self):
        if self.retry_id is not None:
            self.root.after_cancel(self.retry_id)
            self.retry_id=None
        self.recover=False
        self.retry_delay=1
        self.resume_paused=False

    def reconnect(self):
        self.retry_id=None
        if self.closed or self.source or not self.recover:
            return
        # An explicitly opened vendor app takes precedence over background retries.
        if self.device=='legacy' and platform.vendor():
            self.cancel_retry()
            self.note.set(tr('Reconnect cancelled'))
            return
        self.begin(retrying=True)

    def begin(self,trial=False,retrying=False,automatic=False):
        if self.preview or self.source or (trial and self.device in ('pointer','nano')):
            return
        if not retrying:
            self.cancel_retry()
            self.recover=automatic and not trial and self.device not in ('pointer','nano')
        self.info.set(tr('Connecting…'))
        self.root.update_idletasks()
        try:
            if self.device=='legacy':
                subprocess.run([str(platform.BRIDGE),'--check'],check=True,timeout=5,creationflags=subprocess.CREATE_NO_WINDOW)
                if platform.vendor():
                    self.return_to_vendor=True
                    platform.close_original()
            self.source=devices.open_source(self.device,platform)
            self.camera_settings()
            self.trial=trial
            self.count=self.detected=self.moves=0
            self.control=self.make_controller(trial)
            self.control.paused=self.resume_paused
            self.desktop_wait=False
            self.start.state(['disabled'])
            self.try_button.state(['disabled'])
            self.last_data=self.epoch=self.sample=time.monotonic()
            self.frames=self.fps=0
            self.seen=False
            if self.device in ('pointer','nano'):
                self.control.dwell_action='none'
                if self.device=='nano':
                    self.run_nano('read')
            if self.cfg['dwell'] and not trial:
                self.bar()
            self.note.set(tr('Minimize or close to hide the window in the system tray. Tracking stays on.') if self.tray and self.tray.ready else tr('Tracking stays on when you minimize the window.'))
            def read(source,events):
                try:
                    if WIN:
                        platform.prioritize_input()
                    for frame in source.frames():
                        events.put((time.monotonic(),frame))
                except Exception as e:
                    events.put((time.monotonic(),e))
            events=queue.SimpleQueue()
            self.input_error=None
            self.stop_input=threading.Event()
            self.worker=threading.Thread(target=self.input_loop,args=(self.stop_input,events),
                                         name='HugaMus input',daemon=True)
            self.worker.start()
            threading.Thread(target=read,args=(self.source,events),daemon=True).start()
            if not trial and self.device not in ('pointer','nano') and not self.return_to_vendor:
                self.recover=True
        except Exception as e:
            self.failed(e,retry=self.recover)

    def stop(self,restore=False,retrying=False):
        if not retrying:
            self.cancel_retry()
        if self.worker:
            self.stop_input.set()
            self.worker.join()
            self.worker=None
        self.control.release()
        source,self.source=self.source,None
        try:
            if source:
                source.close()
        finally:
            try:
                if WIN and (restore or self.return_to_vendor):
                    platform.restore()
                    self.return_to_vendor=False
            finally:
                self.end_target()

    def failed(self,reason,retry=False):
        retry=retry and self.recover and not (self.trial or self.closed or self.target or self.return_to_vendor)
        if retry and self.source:
            self.resume_paused=self.control.paused
        self.stop(retrying=retry)
        self.trial=False
        self.start.state(['!disabled'])
        self.try_button.state(['!disabled'])
        self.info.set(tr('Disconnected'))
        self.note.set(str(reason))
        self.dots=[]
        if retry:
            delay=self.retry_delay
            self.retry_delay=min(15,delay*2)
            self.info.set(tr('Reconnecting in %d s')%delay)
            self.retry_id=self.root.after(delay*1000,self.reconnect)
            return
        if self.root.state() in ('withdrawn','iconic'):
            self.show()

    def error(self,exc,value,tb):
        import traceback
        traceback.print_exception(exc,value,tb)
        try:
            self.failed(value)
        finally:
            self.root.after(100,self.tick)

    def input_loop(self,stop,events):
        # Windows can run a nested non-client mouse loop until it sees button-up.
        # Nothing here may enter Tk, including through a widget ID or timer.
        previous=None
        try:
            if WIN:
                platform.prioritize_input()
            for item in input_samples(events):
                with self.input_lock:
                    now=time.monotonic()
                    if stop.is_set() or (self.trial and now-self.epoch>=20):
                        return
                    c=self.control
                    if now-self.last_data>.18:
                        c.release()
                        c.last_switch=None
                        self.dots=[]
                    if now-self.last_data>4:
                        raise TimeoutError(tr('No camera data. Check the USB connection.'))
                    if item is None:
                        continue
                    stamp,entry=item
                    if isinstance(entry,Exception):
                        raise entry
                    if now-stamp>.12:
                        c.release()
                        c.last_switch=None
                        continue
                    self.last_data=stamp
                    try:
                        if getattr(self,'desktop_wait',False) or getattr(self.mouse,'pending_up',None):
                            self.mouse.resume_output()
                            self.desktop_wait=False
                        if not self.trial and now-self.key_time>.012:
                            if hasattr(self.mouse,'poll'):
                                self.mouse.poll()
                            c.keys(now,pointer_only=self.device in ('pointer','nano'))
                            self.key_time=now
                        self.frames+=1
                        buttons,self.dots=entry
                        if self.target and buttons!=previous:
                            self.switch_events.put(buttons)
                            previous=buttons
                        if not self.target:
                            previous=None
                        if self.device in ('pointer','nano'):
                            c.observe_pointer(stamp)
                        elif self.trial:
                            self.count+=1
                            self.detected+=bool(self.dots)
                            old=self.mouse.pos()
                            target=c.update(stamp,buttons,self.dots)
                            if target and target!=old and target==self.mouse.pos():
                                self.moves+=1
                        else:
                            c.update(stamp,buttons,self.dots)
                        if c.raw is not None:
                            self.seen=True
                    except DesktopUnavailable:
                        # Lock, user switch or a secure desktop can reject cursor I/O.
                        # Discard this frame and all stale press edges. Keep the camera alive.
                        self.desktop_wait=True
                        c.release()
                        c.last_switch=c.previous_keys=None
                        c.precision=c.scroll=False
                        c.activated=False
                        previous=None
        except Exception as exc:
            self.input_error=exc
        finally:
            with self.input_lock:
                self.control.release()

    def tick(self):
        now=time.monotonic()
        self.sync_smart()
        if self.source:
            while self.target and not self.switch_events.empty():
                self.target.sample(self.switch_events.get())
            if self.input_error is not None:
                self.failed(self.input_error,retry=True)
            elif now-self.epoch>10 and now-self.last_data<.18:
                self.retry_delay=1
            if self.source and self.trial and now-self.epoch>=20:
                self.stop()
                self.trial=False
                self.start.state(['!disabled'])
                self.try_button.state(['!disabled'])
                self.info.set(tr('Test complete'))
                self.dots=[]
                result=tr('Frames %d   ·   With a dot %d   ·   Verified moves %d')%(self.count,self.detected,self.moves)
                self.note.set(result)
                profiles.BASE.mkdir(parents=True,exist_ok=True)
                (profiles.BASE/'last-test.txt').write_text(result,encoding='utf-8')
            if self.source and not self.trial and WIN and self.return_to_vendor and not self.seen and now-self.epoch>18:
                self.failed(tr('No marker detected in 18 seconds. SmartNAV has resumed.'))
        self.service_tray()
        if self.closed:
            return
        if now-self.draw_time>.09:
            self.draw_time=now
            self.draw(now)
        self.root.after(40 if self.source else 80,self.tick)

    def draw(self,now):
        c=self.control
        if self.source:
            if self.trial:
                self.note.set(tr('Clicks disabled   ·   %d s left   ·   Move your head slowly   ·   Verified moves %d')%(max(0,20-int(now-self.epoch)),self.moves))
            if now-getattr(self,'sample',0)>=1:
                self.fps=round(self.frames/max(.001,now-getattr(self,'sample',self.epoch)))
                self.frames=0
                self.sample=now
            status=(tr('Waiting for desktop') if self.desktop_wait else tr('Paused') if c.paused else tr('Precision') if c.precision else tr('Active') if self.device in ('pointer','nano') else tr('Scroll') if c.scroll else
                          tr('Tracking') if c.raw else tr('Searching') if not self.dots else tr('Waiting'))
            if self.info.get()!=status:
                self.info.set(status)
        self.update_runbox()
        if getattr(self,'small',None):
            for k,b in self.compact.items():
                active=k!='center' and getattr(c,'paused' if k=='pause' else k,False)
                if getattr(b,'active',None)!=active:
                    b.active=active
                    b.configure(style='Selected.TButton' if active else 'TButton',
                                text='   '+(tr('Resume') if k=='pause' and active else LABEL[k]),
                                image=self.art[('play' if k=='pause' and active else k)+('mint' if active else 'light')])
        if self.toolbar:
            for k,b in self.tools.items():
                selected=k==(c.dwell_action if self.cfg['dwell'] else 'none')
                if getattr(b,'selected',None)!=selected:
                    b.selected=selected
                    b.configure(style='Main.TButton' if selected else 'TButton')
        if self.root.state() in ('withdrawn','iconic'):
            return
        for k,b in self.mode_buttons.items():
            on=getattr(c,'paused' if k=='pause' else k,False) if k!='center' else False
            text=tr('Resume') if k=='pause' and on else LABEL[k]
            code=self.cfg['hotkeys'][KEYS.index(k)]
            icon='play' if k=='pause' and on else k
            state=(on,text,code)
            if getattr(b,'shown',None)!=state:
                b.shown=state
                b.configure(text='   '+text,style='On.TButton' if on else 'Tool.TButton',
                            image=self.art[icon+('mint' if on else 'light')])
                self.badges[k].configure(text=CODES.get(code,str(code)) if code else '',
                                         bg='#203d40' if on else FIELD)
        if self.progress['value']!=c.progress:
            self.progress['value']=c.progress
        if self.cfg['dwell'] and self.source:
            if not self.progress.winfo_manager():
                self.progress.pack(fill='x',pady=(self.px(5),0))
        else:
            self.progress.pack_forget()
        state=(bool(self.source),bool(c.raw),self.fps,len(self.dots),self.nano_active,
               self.smart_status.get(),self.smart_strength,self.click_delay,c.paused,self.cfg['pointer_assist'])
        if state!=getattr(self,'last_display',None):
            self.last_display=state
            self.live.configure(fg=MINT if self.source and c.raw else SUB)
            self.status.set((tr('%d fps    ·    %d %s')%(self.fps,len(self.dots),tr('dot') if len(self.dots)==1 else tr('dots'))) if self.source else 'USB    ·    SmartNav 4')
            if self.device=='nano':
                speed=('%d%%' % self.nano_active[0]) if self.nano_active else '—'
                self.status.set(tr('Speed')+'   '+speed+'\nSmartCU   '+self.smart_status.get()+
                                (' · '+str(self.smart_strength) if self.smart_session else '')+
                                '\n'+tr('Click assistance')+'   '+str(self.click_delay)+' ms')
            elif self.device=='pointer':
                self.status.set(tr('Pointer gain active') if self.cfg['pointer_assist'] and self.source and not c.paused else tr('Standard pointer speed'))
        if self.device in ('pointer','nano'):
            return
        points=(bool(self.source),self.dots,self.cfg['min_area'],self.cfg['max_area'])
        if points==getattr(self,'last_points',None):
            return
        self.last_points=points
        v=self.view
        v.delete('live')
        w,h=self.px(244),self.px(183)
        for x,y,a in self.dots:
            px,py=w*(1-x/640),h*y/480
            kind='point' if self.cfg['min_area']<=a<=self.cfg['max_area'] else 'reject'
            v.create_image(px,py,image=self.art[kind],tags='live')
        if not self.dots:
            v.create_text(w/2,h/2,text=tr('System pointer') if self.device in ('pointer','nano') else tr('Finding marker…') if self.source else tr('Camera idle'),
                          fill=FG,font=self.face(14,True),tags='live')

    def close(self,restore=False):
        if self.closed:
            return
        if self.nano_job_action in ('apply','off','login'):
            self.root.after(100,lambda:self.close(restore))
            return
        self.closed=True
        try:
            self.stop_smart()
            if getattr(self,'strength_timer',None):
                self.save_smart_strength()
            if getattr(self,'delay_timer',None):
                self.save_click_delay()
            if self.scroll_timer:
                self.save_scroll_options()
            self.stop(restore and not self.preview)
        finally:
            if self.tray:
                self.tray.close()
            if WIN:
                platform.c.windll.winmm.timeEndPeriod(1)
            self.root.destroy()


if __name__=='__main__':
    login=WIN and '--login' in sys.argv
    if login:
        os.environ['HUGAMOUSE_INPUT']='nano'
    root=tk.Tk()
    if login:
        root.withdraw()
    try:
        app=App(root,'--preview' in sys.argv)
        if login:
            if not app.tray or not app.tray.ready:
                root.deiconify()
            root.after(250,app.login)
        elif '--start' in sys.argv:
            root.after(250,app.login if app.device=='nano' else lambda:app.begin(automatic=True))
        if '--trial' in sys.argv:
            root.after(250,lambda:app.begin(True))
        if '--click-test' in sys.argv:
            root.after(250,app.click_test)
        if '--preview' in sys.argv:
            root.after(1200,app.close)
        root.mainloop()
    except Exception as exc:
        messagebox.showerror(tr('Huga Mouse'),str(exc))
        raise
