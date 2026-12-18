"""Device selection is independent of the desktop pointer implementation."""
import os
import threading

from language import tr
import smartnav_usb


def choices(legacy=False):
    options={'usb':tr('Direct USB · SmartNav 4')}
    if legacy:
        options['legacy']=tr('SmartNAV compatibility')
    options['pointer']=tr('System pointer · speed and clicks')
    if os.name=='nt':
        options['nano']='HeadMouse Nano · SmartCU'
    return options


def preferred(legacy=False):
    default='legacy' if legacy and smartnav_usb.windows_binding()!='winusb' else 'usb'
    choice=os.environ.get('HUGAMOUSE_INPUT',default).lower()
    if choice not in choices(legacy):
        raise ValueError(tr('Unavailable input. Check HUGAMOUSE_INPUT.'))
    return choice


class PointerClock:
    """Sample only the OS pointer, without claiming any physical HID interface."""
    def __init__(self):
        self.stop=threading.Event()

    def frames(self):
        while not self.stop.wait(.008):
            yield 12, []

    def command(self,msg):
        pass

    def close(self):
        self.stop.set()


def open_source(choice,platform):
    if choice=='usb':
        return smartnav_usb.Source()
    if choice in ('pointer','nano'):
        return PointerClock()
    if choice=='legacy':
        return platform.Source()
    raise ValueError(choice)
