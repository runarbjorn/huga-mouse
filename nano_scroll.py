"""Right-button hold to scroll. Pure gesture logic, no OS calls."""
import json
from dataclasses import dataclass, asdict

@dataclass(frozen=True)
class ScrollOptions:
    enabled: bool = False
    hold_ms: int = 200
    sensitivity: int = 5
    axes: int = 0  # both, vertical only, horizontal only
    reverse_x: bool = False
    reverse_y: bool = False

    def __post_init__(self):
        if not all(type(v) is bool for v in (self.enabled,self.reverse_x,self.reverse_y)):
            raise ValueError('Invalid scroll switch')
        for v,lo,hi in ((self.hold_ms,100,1000),(self.sensitivity,1,10),(self.axes,0,2)):
            if type(v) is not int or not lo<=v<=hi:
                raise ValueError('Invalid scroll option')

    def encode(self):
        return json.dumps(asdict(self),separators=(',',':'))

    @classmethod
    def load(cls,base):
        try:
            return cls(**json.loads((base/'nano-scroll.json').read_text(encoding='utf-8')))
        except (OSError,TypeError,ValueError):
            return cls()

    def save(self,base):
        base.mkdir(parents=True,exist_ok=True)
        tmp=base/'nano-scroll.tmp'
        tmp.write_text(self.encode(),encoding='utf-8')
        tmp.replace(base/'nano-scroll.json')


class HoldScroll:
    def __init__(self):
        self.cancel()

    def cancel(self):
        self.options=None
        self.delta=[0,0]
        self.scrolled=False

    def begin(self,now,options):
        self.cancel()
        if options.enabled:
            self.options=options
            self.started=self.last=now
        return self.options is not None

    def expired(self,now):
        return bool(self.options and (now-self.last>3 or now-self.started>60))

    def move(self,now,dx,dy):
        cfg=self.options
        if not cfg or self.expired(now):
            self.cancel()
            return (0,0)
        self.last=now
        if now<self.started+cfg.hold_ms/1000:
            return (0,0)
        if cfg.axes==1:
            dx=0
        elif cfg.axes==2:
            dy=0
        # Reject minor off-axis jitter but allow deliberate diagonal movement.
        elif abs(dx)>2*abs(dy):
            dy=0
        elif abs(dy)>2*abs(dx):
            dx=0
        pixels=round(20*5/cfg.sensitivity)
        ticks=[0,0]
        for axis,d in enumerate((dx,dy)):
            self.delta[axis]+=max(-3*pixels,min(3*pixels,d))
            ticks[axis]=int(self.delta[axis]/pixels)
            self.delta[axis]-=ticks[axis]*pixels
        self.scrolled |= bool(ticks[0] or ticks[1])
        return (-ticks[0] if cfg.reverse_x else ticks[0],ticks[1] if cfg.reverse_y else -ticks[1])

    def finish(self,now):
        click=bool(self.options and not self.scrolled and not self.expired(now))
        self.cancel()
        return click
