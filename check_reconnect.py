"""Exercise the real Tk timers and input worker with a simulated camera and cursor."""
from contextlib import ExitStack
import os
import threading
import tempfile
from pathlib import Path
import time
from unittest.mock import patch

import hugamus
from motion import defaults
from test_hugamus import Mouse


class Source:
    def __init__(self):
        self.closed=threading.Event()
        self.interrupted=False
        self.silent=False

    def command(self,value):
        pass

    def frames(self):
        while not self.closed.wait(.01):
            if self.interrupted:
                raise OSError('unplugged')
            if not self.silent:
                yield 12, [(320,240,50)]

    def close(self):
        self.closed.set()


def check():
    first,second,third=Source(),Source(),Source()
    with ExitStack() as stack:
        base=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch('profiles.BASE',base))
        stack.enter_context(patch('profiles.FILE',base/'profiles.json'))
        stack.enter_context(patch.dict(os.environ,HUGAMOUSE_INPUT='usb'))
        stack.enter_context(patch('profiles.read',return_value=('test',{'test':defaults()})))
        stack.enter_context(patch.object(hugamus.platform,'Mouse',return_value=Mouse()))
        if hugamus.WIN:
            stack.enter_context(patch('tray.Tray',side_effect=OSError('no tray in test')))
        opened=stack.enter_context(patch('devices.open_source',side_effect=[
            OSError('not attached at login'),first,second,third]))
        root=hugamus.tk.Tk()
        root.withdraw()
        app=hugamus.App(root)
        stack.callback(app.close)
        errors=[]
        root.report_callback_exception=lambda kind,exc,tb:errors.append(exc)
        def until(condition,timeout=5):
            deadline=time.monotonic()+timeout
            while not condition():
                root.update()
                assert not errors,errors
                assert time.monotonic()<deadline,app.note.get()
                time.sleep(.01)
        app.begin(automatic=True)
        assert app.retry_id is not None
        until(lambda:app.source is first and app.seen)
        app.toggle('pause')
        first.interrupted=True
        until(lambda:app.source is second and app.frames>0)
        assert first.closed.is_set() and app.control.paused
        app.toggle('pause')
        until(lambda:app.seen)
        second.silent=True
        until(lambda:app.source is third and app.seen,11)
        assert second.closed.is_set() and not app.control.paused
        assert opened.call_count==4
        third.interrupted=True
        until(lambda:app.retry_id is not None)
        app.stop()
        assert app.retry_id is None and third.closed.is_set()
    print('PASS login delay, disconnect, pause, frame timeout, resume, cancel')


if __name__=='__main__':
    check()
