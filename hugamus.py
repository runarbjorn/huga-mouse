"""Huga Mouse – control panel and frame pump. No input is injected in preview mode."""
from language import tr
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
import smartnav_usb
from motion import Controller, defaults, ACTIONS, KEYS

WIN = os.name=='nt'
if WIN:
    import windows as platform
else:
    import x11 as platform

from panel import Panel, CODES, LABEL, MINT, SUB, FIELD, FG, BG, PANEL


class App(Panel):
    def __init__(self, root, preview=False):
        self.root, self.preview = root, preview
        self.can_restore=WIN and platform.SN.is_file()
        legacy=self.can_restore and platform.SN.with_name('cameradll.dll').is_file() and platform.BRIDGE.is_file()
        self.options=devices.choices(legacy)
        self.device=devices.preferred(legacy)
        root.title(tr('Huga Mouse'))
        self.tray=None
        self.was_zoomed=False
        self.mouse = platform.Mouse()
        self.name, self.profiles = profiles.read()
        self.cfg = self.profiles[self.name]
        self.control = Controller(self.mouse,self.cfg,preview)
        self.source = self.toolbar = None
        self.target = None
        self.trial = False
        self.dots = []
        self.input_lock = threading.RLock()
        self.worker = None
        self.input_error = None
        self.switch_events = queue.SimpleQueue()
        self.return_to_vendor = self.closed = self.busy = False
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
        self.select_device(self.device)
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

    def select_device(self,choice):
        if self.source or choice not in self.options:
            return
        self.device=choice
        self.last_points=self.last_display=None
        self.control.reset()
        if self.tray:
            self.tray.can_restore=self.can_restore and choice=='legacy'
        self.root.title(tr('Huga Mouse')+'   •   '+self.options[choice])
        self.note.set({
            'legacy':tr('Select “Take over from SmartNAV” to start tracking.'),
            'usb':tr('Direct USB is experimental. Select Camera to import firmware or change the input.'),
            'pointer':tr('Your device moves the pointer. Select an action on the dwell toolbar to enable automatic clicks.'),
        }[choice])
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
        self.page(tr('Clicks'))
        self.section(tr('Switches and clicks'))
        ttk.Button(self.row(),text=tr('Test clicks on a blue screen · 25 s'),command=self.click_test).pack(anchor='w')
        for n in ('1','2'):
            row = self.row()
            ttk.Label(row,text=tr('Switch ')+n,width=9).pack(side='left')
            self.combo(row,{k:LABEL[k] for k in ACTIONS},self.cfg['switch'+n],lambda v,i=n:self.change('switch'+i,v))
            self.check('sticky'+n,tr('Toggle'),row)
        self.check('release_click',tr('Click on release'))
        self.check('assist',tr('Briefly hold the pointer still after a click'))
        self.section(tr('Dwell clicks'))
        self.check('dwell',tr('Click automatically when the pointer stops'))
        self.slider('delay',tr('Dwell time'),350,4000,' ms')
        self.slider('radius',tr('Movement tolerance'),2,80,' px')
        self.check('sound',tr('Play a sound on dwell click'))
        self.help(tr('Choose an action on the dwell toolbar. To drag, dwell once to pick up and again to drop. Pause releases held buttons.'))
        self.page(tr('Shortcuts'))
        self.section(tr('Keyboard'))
        for i,key in enumerate(KEYS):
            row=self.row()
            ttk.Label(row,text=LABEL[key],width=15).pack(side='left')
            self.combo(row,CODES,self.cfg['hotkeys'][i],lambda v,j=i:self.binding(j,v))
            v=tk.BooleanVar(value=self.cfg['sticky'][i])
            ttk.Checkbutton(row,text=tr('Toggle'),variable=v,command=lambda j=i,var=v:self.binding(j,var.get(),True)).pack(side='left')
        self.help(tr('Toggle switches the action on or off with each press. Otherwise, hold the key down. Other apps may also receive these keys.'))
        self.page(tr('Behavior'))
        self.section(tr('Automatic pauses'))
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
        self.page(tr('Camera'))
        self.section(tr('Input device'))
        self.device_box=self.combo(self.row(),self.options,self.device,self.select_device,32)
        self.import_button=self.button(self.row(),tr('Import firmware'),self.import_firmware)
        self.import_button.pack(anchor='w')
        self.run_state=None
        self.update_runbox()
        self.section(tr('Lighting and sensitivity'))
        self.check('ir',tr('Infrared illumination'))
        self.slider('threshold',tr('Light threshold'),30,253)
        self.slider('min_area',tr('Minimum dot size'),1,100)
        self.slider('max_area',tr('Maximum dot size'),100,4000)
        self.help(tr('A green dot in the camera panel is within the size limits. Lower the light threshold if the marker is hard to detect. No photos are saved.'))
        self.page(tr('Settings'))
        self.section(tr('Profiles'))
        row=self.row()
        self.button(row,tr('New profile'),self.new,'plus').pack(side='left')
        self.button(row,tr('Reset to defaults'),self.reset,'back').pack(side='left',padx=10)
        for name,fn in [(tr('Import SmartNAV XML'),self.xml),(tr('Delete current profile'),self.delete)]:
            ttk.Button(self.row(),text=name,command=fn).pack(anchor='w')
        self.help(tr('Changes take effect immediately. Save your profile to keep them for next time. Your SmartNAV files stay unchanged.'))
        self.help(tr('Settings file · ')+str(profiles.FILE))
        self.section(tr('Huga Mouse'))
        if WIN:
            self.help(tr('Minimize or close to hide the window in the system tray. Click the tray icon or launch HugaMouse.exe to reopen it.'))
        self.button(self.row(),tr('Quit Huga Mouse'),self.close,'exit').pack(anchor='w')
        self.tabs.select(old)
        self.busy=False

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
        if self.device=='pointer' and key=='dwell':
            with self.input_lock:
                self.control.dwell_action='left' if value else 'none'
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
            self.control=Controller(self.mouse,self.cfg,self.preview or self.trial)
            if self.device=='pointer':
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
        if self.device=='pointer' and key!='pause':
            return
        if self.source and not self.preview and not self.trial:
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
        if not self.source:
            self.begin()
        if self.source:
            target=Target(self)
            handle=target.canvas.winfo_id()
            with self.input_lock:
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

    def begin(self,trial=False):
        if self.preview or self.source or (trial and self.device=='pointer'):
            return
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
            self.control=Controller(self.mouse,self.cfg,test=trial)
            self.start.state(['disabled'])
            self.try_button.state(['disabled'])
            self.last_data=self.epoch=self.sample=time.monotonic()
            self.frames=self.fps=0
            self.seen=False
            if self.device=='pointer':
                self.control.dwell_action='none'
            if (self.cfg['dwell'] or self.device=='pointer') and not trial:
                self.bar()
            self.note.set(tr('Minimize or close to hide the window in the system tray. Tracking stays on.') if self.tray and self.tray.ready else tr('Tracking stays on when you minimize the window.'))
            def read(source,events):
                try:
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
        except Exception as e:
            self.failed(str(e))

    def stop(self,restore=False):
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

    def failed(self,reason):
        self.stop()
        self.trial=False
        self.start.state(['!disabled'])
        self.try_button.state(['!disabled'])
        self.info.set(tr('Disconnected'))
        self.note.set(str(reason))
        self.dots=[]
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
            while not stop.is_set():
                try:
                    item=events.get(timeout=.025)
                except queue.Empty:
                    item=None
                now=time.monotonic()
                if stop.is_set() or (self.trial and now-self.epoch>=20):
                    return
                with self.input_lock:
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
                    if not self.trial and now-self.key_time>.012:
                        if hasattr(self.mouse,'poll'):
                            self.mouse.poll()
                        c.keys(now,pointer_only=self.device=='pointer')
                        self.key_time=now
                    self.last_data=stamp
                    self.frames+=1
                    buttons,self.dots=entry
                    if self.target and buttons!=previous:
                        self.switch_events.put(buttons)
                        previous=buttons
                    if not self.target:
                        previous=None
                    if self.device=='pointer':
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
        except Exception as exc:
            self.input_error=exc
        finally:
            with self.input_lock:
                self.control.release()

    def tick(self):
        now=time.monotonic()
        if self.source:
            while self.target and not self.switch_events.empty():
                self.target.sample(self.switch_events.get())
            if self.input_error is not None:
                self.failed(self.input_error)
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
            status=(tr('Paused') if c.paused else tr('Active') if self.device=='pointer' else tr('Scroll') if c.scroll else tr('Precision') if c.precision else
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
        state=(bool(self.source),bool(c.raw),self.fps,len(self.dots))
        if state!=getattr(self,'last_display',None):
            self.last_display=state
            self.live.configure(fg=MINT if self.source and c.raw else SUB)
            self.status.set((tr('%d fps    ·    %d %s')%(self.fps,len(self.dots),tr('dot') if len(self.dots)==1 else tr('dots'))) if self.source else 'USB    ·    SmartNav 4')
            if self.device=='pointer':
                self.status.set(tr('Dwell clicks only'))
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
            v.create_text(w/2,h/2,text=tr('System pointer') if self.device=='pointer' else tr('Finding marker…') if self.source else tr('Camera idle'),
                          fill=FG,font=self.face(14,True),tags='live')

    def close(self,restore=False):
        if self.closed:
            return
        self.closed=True
        try:
            self.stop(restore and not self.preview)
        finally:
            if self.tray:
                self.tray.close()
            if WIN:
                platform.c.windll.winmm.timeEndPeriod(1)
            self.root.destroy()


if __name__=='__main__':
    root=tk.Tk()
    try:
        app=App(root,'--preview' in sys.argv)
        if '--start' in sys.argv:
            root.after(250,app.begin)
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
