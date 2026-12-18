"""Timed local click target for Huga Mouse. Only real events received by Tk are counted."""
from language import tr
import time
import tkinter as tk
from collections import Counter
import json
import profiles


class Target:
    def __init__(self, app):
        self.app = app
        self.result = Counter()
        self.last = None
        self.pressed = set()
        self.events = []
        self.top = tk.Toplevel(app.root)
        self.top.title(tr('Huga Mouse • Click test'))
        self.top.configure(bg='#102838')
        self.top.attributes('-fullscreen',True)
        self.top.attributes('-topmost',True)
        self.canvas = tk.Canvas(self.top,bg='#102838',highlightthickness=0)
        self.canvas.pack(fill='both',expand=True)
        self.canvas.bind('<ButtonPress>',lambda e:self.record(e,True))
        self.canvas.bind('<ButtonRelease>',lambda e:self.record(e,False))
        self.top.protocol('WM_DELETE_WINDOW',self.stop)
        self.top.bind('<Escape>',self.stop)
        self.top.update_idletasks()
        self.top.focus_force()
        self.start=time.monotonic()
        self.draw()

    def record(self,event,down):
        if event.num not in (1,2,3):
            return
        key={1:'left',2:'middle',3:'right'}[event.num]
        if down:
            self.pressed.add(key)
        elif key in self.pressed:
            self.result[key]+=1
            self.pressed.remove(key)
        self.events.append((round(time.monotonic()-self.start,2),key,int(down)))

    def sample(self,state):
        if state != self.last:
            if self.last is not None:
                for n,bit in ((1,4),(2,8)):
                    if (state^self.last)&bit and not state&bit:
                        self.result['switch'+str(n)]+=1
            self.last=state

    def draw(self):
        if not self.top.winfo_exists():
            return
        self.remaining=25-int(time.monotonic()-self.start)
        if self.remaining<=0:
            self.stop()
            return
        v=self.canvas
        w,h=v.winfo_width(),v.winfo_height()
        v.delete('all')
        def label(y,text,sz,color='white'):
            v.create_text(w/2,h*y,text=text,font=(self.app.font,sz,'bold'),fill=color)
        label(.13,tr('Huga Mouse    /    Click test'),19,'#85ded6')
        label(.28,tr('Click the left button, then the right button.'),21)
        label(.36,tr('Click anywhere in the blue area.'),15,'#bad4dc')
        if self.app.device!='pointer':
            tracking=bool(self.app.control.raw)
            label(.70,tr('Marker visible') if tracking else tr('Finding marker…'),
                  15,'#79ebcb' if tracking else '#ffce84')
        for x,key,title in ((.29,'left',tr('Left')),(.50,'middle',tr('Middle')),(.71,'right',tr('Right'))):
            v.create_text(w*x,h*.50,text=title,font=(self.app.font,18),fill='white')
            v.create_text(w*x,h*.60,text=tr('Down') if key in self.pressed else self.result[key],
                          font=(self.app.font,30,'bold'),fill='#79ebcb')
        label(.79,tr('Closing in %d seconds')%self.remaining,16)
        label(.86,tr('Press Esc to finish early'),13,'#bad4dc')
        self.top.after(90,self.draw)

    def stop(self,*_):
        if self.app.target is self:
            self.app.finish_click_test()

    def close(self):
        self.top.destroy()
        data=dict(counts=dict(self.result),events=self.events)
        profiles.BASE.mkdir(parents=True,exist_ok=True)
        (profiles.BASE/'last-click-test.json').write_text(json.dumps(data),encoding='utf-8')
        return tr('Left %d    ·    Middle %d    ·    Right %d')%tuple(self.result[k] for k in ('left','middle','right'))
