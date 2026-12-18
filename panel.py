"""Huga Mouse desktop controls. The skin is bundled. No network or runtime image libraries."""
from language import tr
from pathlib import Path
from zipfile import ZipFile
from io import BytesIO
import os
import tkinter as tk
from tkinter import ttk
from motion import ACTIONS, KEYS

WIN = os.name=='nt'
LABEL = dict(left=tr('Left'),right=tr('Right'),middle=tr('Middle'),double=tr('Double click'),drag=tr('Drag'),
             center=tr('Center pointer'),precision=tr('Precision'),scroll=tr('Scroll'),pause=tr('Pause'),none=tr('Off'))
CODES = {0:tr('Off'),91:tr('Left Win'),92:tr('Right Win'),**{111+k:'F'+str(k) for k in range(1,25)}}
BG, SIDE, PANEL, FIELD = '#10151f','#151c28','#1b2432','#273448'
FG, SUB, FAINT, MINT, LINE = '#eff6ff','#b4c2d6','#97aac3','#65e1c0','#304057'
PATH = Path(__file__).resolve().parent
PAGES = [(tr('Movement'),'move'),(tr('Clicks'),'click'),(tr('Shortcuts'),'keys'),
         (tr('Behavior'),'sliders'),(tr('Devices'),'camera'),(tr('Settings'),'settings')]


class Panel:
    def px(self,n):
        return round(n*self.scale)

    def face(self,n,bold=False):
        return (self.strong if bold else self.font,-self.px(n),'bold' if bold and not WIN else 'normal')

    def style_ui(self):
        r=self.root
        r.configure(bg=BG)
        dpi=r.winfo_fpixels('1i')/96
        limit=min(r.winfo_screenheight()/795,r.winfo_screenwidth()/1090)
        percent=max(100,min(200,round(dpi*4)*25,int(limit*4)*25))
        self.scale=percent/100
        self.font='Segoe UI' if WIN else 'DejaVu Sans'
        self.strong='Segoe UI Semibold' if WIN else self.font
        self.art={}
        with ZipFile(BytesIO((PATH/'controls.zip').read_bytes())) as z:
            for f in z.namelist():
                if f.startswith(str(percent)+'/'):
                    self.art[Path(f).stem]=tk.PhotoImage(master=r,data=z.read(f))
        r.iconphoto(True,self.art['brand'])
        r.option_add('*Font',self.face(14))
        r.option_add('*TCombobox*Listbox.background',FIELD)
        r.option_add('*TCombobox*Listbox.foreground',FG)
        r.option_add('*TCombobox*Listbox.selectBackground','#34685f')
        r.option_add('*TCombobox*Listbox.selectForeground',FG)
        r.option_add('*TCombobox*Listbox.font',self.face(15))
        style=ttk.Style(r)
        self.style=style
        style.theme_use('clam')
        style.configure('.',background=BG,foreground=FG,font=self.face(14))
        style.configure('TLabel',background=PANEL,foreground=FG)
        style.configure('TFrame',background=PANEL)
        style.configure('Body.TFrame',background=BG)
        style.configure('Side.TFrame',background=SIDE)
        style.configure('TSeparator',background=LINE)
        style.configure('TProgressbar',background=MINT,troughcolor=FIELD,borderwidth=0)
        style.configure('Click.TNotebook',background=BG,borderwidth=0)
        style.configure('Click.TNotebook.Tab',padding=(self.px(14),self.px(8)),background=FIELD,foreground=FG)
        style.map('Click.TNotebook.Tab',background=[('selected',MINT),('active',LINE)],
                  foreground=[('selected',BG)])
        style.layout('Pages.TNotebook',[('null',{'sticky':'nswe'})])
        style.layout('Pages.TNotebook.Tab',[])
        style.configure('Pages.TNotebook',borderwidth=0,background=BG,tabmargins=0)
        def element(name,base,*states,radius=11):
            style.element_create(name,'image',self.art[base],
                                 *((state,self.art[img]) for state,img in states),
                                 border=self.px(radius),width=self.px(40),height=self.px(40),
                                 padding=0,sticky='nsew')
        def contents(name):
            return [(name,{'sticky':'nswe','children':[('Button.padding',{'sticky':'nswe',
                    'children':[('Button.label',{'sticky':'nswe'})]})]})]
        element('Panel.bg','card',radius=16)
        style.layout('Card.TFrame',[('Panel.bg',{'sticky':'nswe'})])
        style.configure('Card.TFrame',background=BG)
        for name,normal,over,fg,back,align in [
            ('TButton','btn','hover',FG,PANEL,'center'),
            ('Base.TButton','btn','hover',FG,BG,'center'),
            ('Save.TButton','accent','bright',BG,BG,'center'),
            ('Main.TButton','accent','bright',BG,PANEL,'center'),
            ('Selected.TButton','hold','hold',MINT,PANEL,'center'),
            ('Nav.TButton','ghost','btn',SUB,SIDE,'w'),
            ('Here.TButton','nav','hold',MINT,SIDE,'w'),
            ('Soft.TButton','flat','btn',SUB,PANEL,'w'),
            ('Tool.TButton','btn','hover',FG,PANEL,'w'),
            ('On.TButton','hold','hold',MINT,PANEL,'w')]:
            node='Plate'+name.replace('.','')
            element(node,normal,('disabled',normal),('pressed','hold'),('focus','focus'),('active',over))
            style.layout(name,contents(node))
            style.configure(name,background=back,foreground=fg,anchor=align,compound='left',width=0,
                            font=self.face(14,True),padding=(self.px(13),self.px(10)))
            style.map(name,foreground=[('disabled','#91a3bb'),('pressed',MINT),('focus',FG),('active',fg if fg==BG else FG)])
        style.configure('Nav.TButton',padding=(self.px(11),self.px(13)))
        style.configure('Here.TButton',padding=(self.px(11),self.px(13)))
        style.configure('Tool.TButton',padding=(self.px(12),self.px(10)))
        style.element_create('Switch','image',self.art['off'],('selected','focus',self.art['onfocus']),
                             ('selected',self.art['on']),('focus',self.art['offfocus']),sticky='')
        style.layout('TCheckbutton',[('Checkbutton.padding',{'sticky':'nswe','children':[
            ('Switch',{'side':'right','sticky':''}),('Checkbutton.label',{'side':'left','sticky':'w'})]})])
        style.configure('TCheckbutton',background=PANEL,foreground=FG,font=self.face(14),padding=(0,self.px(6)))
        style.map('TCheckbutton',background=[('active',PANEL)],foreground=[('active',MINT),('focus',MINT)])
        element('Drop','btn',('focus','focus'),('active','hover'))
        style.element_create('Arrow','image',self.art['chevronlight'],sticky='')
        style.layout('TCombobox',[('Drop',{'sticky':'nswe','children':[
            ('Combobox.padding',{'sticky':'nswe','children':[('Arrow',{'side':'right','sticky':''}),
            ('Combobox.textarea',{'sticky':'nswe'})]})]})])
        style.configure('TCombobox',padding=(self.px(12),self.px(10)),arrowsize=self.px(16),
                        fieldbackground=FIELD,background=PANEL,foreground=FG,selectbackground=FIELD,selectforeground=FG)
        style.map('TCombobox',fieldbackground=[('readonly',FIELD)],foreground=[('readonly',FG)],
                  selectforeground=[('readonly',FG)],selectbackground=[('readonly',FIELD)])
        style.configure('Head.TCombobox',background=BG)
        style.configure('TEntry',padding=8,fieldbackground=FIELD,foreground=FG)
        style.configure('Nano.TSpinbox',padding=(self.px(9),self.px(5)),
                        fieldbackground=FIELD,foreground=FG,background=PANEL,arrowcolor=FG,
                        insertcolor=FG,selectbackground='#34685f',selectforeground=FG,
                        bordercolor=LINE,lightcolor=FIELD,darkcolor=FIELD)
        style.map('Nano.TSpinbox',bordercolor=[('focus',MINT)])
        if WIN:
            import ctypes as c
            from windows import U
            r.update_idletasks()
            hwnd=U.GetAncestor(r.winfo_id(),2)
            for attr,value in ((20,1),(35,0x1f1510),(36,0xfff6ef)):
                c.windll.dwmapi.DwmSetWindowAttribute(hwnd,attr,c.byref(c.c_int(value)),4)

    def button(self,parent,text,action,icon=None,style='TButton',shade='light',**kw):
        btn=ttk.Button(parent,text=('   ' if icon else '')+text,command=action,style=style,**kw)
        if icon:
            btn.configure(image=self.art[icon+shade],compound='left')
        return btn

    def text(self,parent,value,size=14,bold=False,fg=FG,bg=PANEL,**kw):
        return tk.Label(parent,text=value,font=self.face(size,bold),fg=fg,bg=bg,bd=0,padx=0,pady=0,**kw)

    def init_panel(self):
        self.style_ui()
        u=self.px
        r=self.root
        side=tk.Frame(r,bg=SIDE,width=u(202))
        side.pack(side='left',fill='y')
        side.pack_propagate(False)
        self.text(side,tr('  Huga Mouse'),19 if WIN else 16,True,bg=SIDE,image=self.art['brand'],compound='left').pack(
            anchor='w',padx=u(14),pady=(u(24),u(37)))
        self.text(side,tr('CONTROL PANEL'),11,True,FAINT,SIDE).pack(anchor='w',padx=u(26),pady=(0,u(10)))
        self.nav=[]
        for index,(name,icon) in enumerate(PAGES):
            b=self.button(side,name,lambda i=index:self.tabs.select(i),icon,'Nav.TButton')
            b.pack(fill='x',padx=u(12),pady=u(2))
            self.nav.append(b)
        footer=tk.Frame(side,bg=SIDE)
        footer.pack(side='bottom',fill='x',pady=(0,u(14)))
        for name,key,fn in [(tr('Dwell toolbar'),'bar',self.bar),(tr('Mini panel'),'mini',self.mini)]:
            self.button(footer,name,fn,key,'Nav.TButton').pack(fill='x',padx=u(12))
        tk.Frame(footer,bg=LINE,height=1).pack(fill='x',padx=u(21),pady=u(9))
        self.exit_button=self.button(footer,tr('Quit Huga Mouse'),self.close,'exit','Nav.TButton')
        self.exit_button.pack(fill='x',padx=u(12))
        wave=tk.Frame(side,bg=SIDE)
        wave.pack(fill='both',expand=True)
        self.text(wave,'',bg=SIDE,image=self.art['wave']).place(relx=.5,rely=.5,anchor='center')
        body=tk.Frame(r,bg=BG)
        body.pack(fill='both',expand=True,padx=u(25),pady=(u(21),u(12)))
        head=tk.Frame(body,bg=BG)
        head.pack(fill='x',pady=(0,u(20)))
        self.heading=self.text(head,tr('Movement'),27,True,bg=BG)
        self.heading.pack(side='left')
        self.button(head,tr('Save'),self.save,'save','Save.TButton','dark').pack(side='right')
        self.choose=ttk.Combobox(head,width=17,state='readonly',textvariable=self.profile,
                                 values=list(self.profiles),style='Head.TCombobox')
        self.choose.pack(side='right',padx=u(10))
        self.choose.bind('<<ComboboxSelected>>',lambda e:self.load(self.profile.get()))
        self.text(head,tr('Profile'),14,False,FAINT,BG).pack(side='right')
        self.notice=self.text(body,'',13,False,SUB,BG,textvariable=self.note,anchor='w',
                               wraplength=u(770),justify='left')
        self.notice.pack(side='bottom',fill='x',pady=(u(11),0))
        self.right=tk.Frame(body,bg=BG)
        self.right.pack(side='right',fill='y',padx=(u(18),0))
        self.monitor()
        self.tabs=ttk.Notebook(body,style='Pages.TNotebook',width=u(482))
        self.tabs.pack(fill='both',expand=True)
        self.tabs.bind('<<NotebookTabChanged>>',self.navigate)
        self.build()
        self.navigate()
        self.root.update_idletasks()
        w=max(u(1050),r.winfo_reqwidth())
        h=max(u(725),r.winfo_reqheight())
        r.minsize(min(w,r.winfo_screenwidth()-24),min(h,r.winfo_screenheight()-95))
        r.geometry(f'{w}x{min(h,r.winfo_screenheight()-90)}')

    def navigate(self,*_):
        if not self.tabs.tabs():
            return
        index=self.tabs.index('current')
        self.heading.configure(text=PAGES[index][0])
        for i,b in enumerate(self.nav):
            b.configure(style='Here.TButton' if i==index else 'Nav.TButton',
                        image=self.art[PAGES[i][1]+('mint' if i==index else 'light')])

    def card(self,parent,pad=18):
        shell=ttk.Frame(parent,style='Card.TFrame')
        shell.pack(fill='x',pady=(0,self.px(14)))
        child=ttk.Frame(shell)
        child.pack(fill='x',expand=True,padx=self.px(pad),pady=self.px(pad))
        return child

    def monitor(self):
        u=self.px
        camera=self.card(self.right,16)
        row=ttk.Frame(camera)
        row.pack(fill='x',pady=(0,u(13)))
        self.device_title=self.text(row,'  SmartNav 4',16,True,image=self.art['radiomint'],compound='left')
        self.device_title.pack(side='left')
        self.live=self.text(row,'',12,True,MINT,textvariable=self.info)
        self.live.pack(side='right')
        self.view=tk.Canvas(camera,width=u(244),height=u(183),bg='#101d2f',highlightthickness=0)
        self.view.pack()
        self.view.create_image(0,0,image=self.art['radar'],anchor='nw')
        self.progress=ttk.Progressbar(camera,maximum=1)
        self.monitor_status=self.text(camera,'',13,False,SUB,textvariable=self.status,justify='left')
        self.monitor_status.pack(anchor='w',pady=(u(9),0))
        self.quick=self.card(self.right,16)
        self.text(self.quick,tr('Quick controls'),16,True).pack(anchor='w',pady=(0,u(6)))
        self.mode_buttons={}
        self.badges={}
        for k in ('pause','center','precision','scroll'):
            b=self.button(self.quick,LABEL[k],lambda n=k:self.toggle(n),k,'Tool.TButton')
            b.pack(fill='x',pady=(u(6),0))
            self.mode_buttons[k]=b
            badge=self.text(b,'',12,True,SUB,FIELD)
            badge.place(relx=1,x=-u(14),rely=.5,anchor='e')
            badge.bind('<Button-1>',lambda e,btn=b:btn.invoke())
            self.badges[k]=badge
        self.runbox=tk.Frame(self.right,bg=BG)
        self.runbox.pack(fill='x')
        self.start=self.button(self.runbox,tr('Start tracking'),
                               self.begin,'play','Save.TButton','dark')
        self.try_button=self.button(self.runbox,tr('Test movement · 20 s'),lambda:self.begin(True),style='Base.TButton')
        self.hide_button=self.button(self.runbox,tr('Hide in system tray') if WIN else tr('Minimize window'),
                                     self.hide,'tray','Base.TButton')
        self.run_state=None
        self.update_runbox()

    def update_runbox(self):
        running=bool(self.source)
        state=running,self.device,self.cfg['pointer_assist']
        if state==self.run_state:
            return
        self.run_state=state
        pointer=self.device=='pointer'
        nano=self.device=='nano'
        pointer_only=pointer or nano
        legacy=self.device=='legacy'
        previous=self.mode_buttons['pause']
        for key in ('center','precision','scroll'):
            button=self.mode_buttons[key]
            if nano or (pointer and key!='precision'):
                button.pack_forget()
                continue
            button.state(['disabled'] if pointer and not self.cfg['pointer_assist'] else ['!disabled'])
            if not button.winfo_manager():
                button.pack(after=previous,fill='x',pady=(self.px(6),0))
            previous=button
        if pointer_only:
            self.view.pack_forget()
        elif not self.view.winfo_manager():
            self.view.pack(before=self.monitor_status)
        self.device_title.configure(text='  '+('HeadMouse Nano' if nano else tr('Pointer') if pointer else 'SmartNav 4'))
        text=tr('Start tracking')
        if pointer:
            text=tr('Start pointer controls')
        elif nano:
            text=tr('Start dwell controls')
        elif legacy:
            text=tr('Take over from SmartNAV')
        self.start.configure(text='   '+text)
        back=legacy and self.can_restore
        self.exit_button.configure(text='   '+(tr('Back to SmartNAV') if back else tr('Quit Huga Mouse')),
                                   image=self.art['backlight' if back else 'exitlight'],
                                   command=lambda:self.close(back))
        if hasattr(self,'device_box') and self.device_box.winfo_exists():
            self.device_box.configure(state='disabled' if running else 'readonly')
            if self.import_button is not None:
                self.import_button.state(['disabled'] if running or self.device!='usb' else ['!disabled'])
            if getattr(self,'change_input_button',None):
                if running:
                    self.change_input_button.pack(anchor='w',pady=self.px(6))
                else:
                    self.change_input_button.pack_forget()
        for widget in (self.start,self.try_button,self.hide_button):
            widget.pack_forget()
        if running:
            self.hide_button.pack(fill='x')
        else:
            self.start.pack(fill='x')
            if not pointer_only:
                self.try_button.pack(fill='x',pady=(self.px(7),0))

    def page(self,name):
        self.page_frame=ttk.Frame(self.tabs,style='Body.TFrame')
        self.tabs.add(self.page_frame,text=name)
        self.tab=self.card(self.page_frame,19)

    def section(self,title):
        if self.tab.winfo_children():
            self.tab=self.card(self.page_frame,19)
        self.text(self.tab,title,17,True).pack(anchor='w',pady=(0,self.px(7)))

    def row(self):
        frame=ttk.Frame(self.tab)
        frame.pack(fill='x',pady=self.px(3))
        return frame

    def check(self,key,text,row=None):
        v=self.vars[key]=tk.BooleanVar(value=self.cfg[key])
        parent=row if row is not None else self.row()
        ttk.Checkbutton(parent,text=text+'   ',variable=v,command=lambda:self.change(key,v.get())).pack(
            side='left',expand=True,fill='x',padx=(0,self.px(8) if row else 0))

    def slider(self,key,text,lo,hi,unit='',*,initial=None,on_change=None):
        u=self.px
        row=self.row()
        v=self.vars[key]=tk.IntVar(value=self.cfg[key] if initial is None else initial)
        show=tk.StringVar()
        top=ttk.Frame(row)
        top.pack(fill='x')
        self.text(top,text).pack(side='left')
        self.text(top,'',15,True,MINT,textvariable=show).pack(side='right')
        track=ttk.Frame(row)
        track.pack(fill='x')
        def shift(d):
            v.set(max(lo,min(hi,v.get()+d)))
        for sign,side,delta in [('minus','left',-1),('plus','right',1)]:
            b=ttk.Button(track,image=self.art[sign+'light'],style='TButton',width=0,compound='none',padding=u(8),
                         command=lambda d=delta:shift(d))
            b.pack(side=side)
        cv=tk.Canvas(track,bg=PANEL,height=u(32),highlightthickness=0,takefocus=True)
        cv.pack(expand=True,fill='x',padx=u(11))
        def paint(*_):
            val=v.get()
            show.set(str(val)+unit)
            a=u(11)
            width=max(1,cv.winfo_width()-2*a)
            x=a+width*(val-lo)/(hi-lo)
            y=u(16)
            cv.delete('all')
            cv.create_line(a,y,width+a,y,fill='#3b4b60',width=u(5),capstyle='round')
            if x>a:
                cv.create_line(a,y,x,y,fill=MINT,width=u(5),capstyle='round')
            cv.create_image(x,y,image=self.art['thumbfocus' if cv.tk.call('focus')==str(cv) else 'thumb'])
        def adjust(*_):
            paint()
            if not self.busy:
                if on_change is not None:
                    on_change(v.get())
                else:
                    self.change(key,v.get())
        def move(e):
            cv.focus_set()
            fraction=(e.x-u(11))/max(1,cv.winfo_width()-2*u(11))
            val=round(lo+(hi-lo)*max(0,min(1,fraction)))
            if val!=v.get():
                v.set(val)
        for e in ('<Configure>','<FocusIn>','<FocusOut>'):
            cv.bind(e,paint)
        for e in ('<Button-1>','<B1-Motion>'):
            cv.bind(e,move)
        for event,d in (('<Left>',-1),('<Right>',1),('<Up>',1),('<Down>',-1)):
            cv.bind(event,lambda e,n=d:shift(n))
        cv.bind('<Home>',lambda e:v.set(lo))
        cv.bind('<End>',lambda e:v.set(hi))
        v.trace_add('write',adjust)
        paint()

    def combo(self,row,options,current,fn,width=13):
        box=ttk.Combobox(row,values=list(options.values()),state='readonly',width=width)
        box.set(options.get(current,str(current)))
        box.bind('<<ComboboxSelected>>',lambda e:fn(list(options)[box.current()]))
        box.pack(side='left',padx=self.px(5))
        return box

    def help(self,text):
        self.text(self.tab,text,13,False,SUB,wraplength=self.px(415),justify='left').pack(
            anchor='w',pady=(self.px(7),0))
