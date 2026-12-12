"""Bounded Windows hardware check. Always hands back the device. Never clicks."""
import queue
import threading
import time
import subprocess
import sys
from collections import Counter
import windows as win


def run(seconds, drive):
    subprocess.run([str(win.BRIDGE), '--check'], check=True, timeout=5)
    original = win.vendor()
    print('before', original, flush=True)
    source = None
    frames = queue.Queue()
    mouse = win.Mouse()
    summary = Counter()
    start = time.monotonic()
    try:
        if original:
            win.close_original()
        print("SmartNAV during test", win.vendor(), flush=True)
        source = win.Source()
        def read():
            try:
                for frame in source.frames():
                    frames.put(frame)
            except Exception as exc:
                frames.put(exc)
        threading.Thread(target=read, daemon=True).start()
        if drive:
            from motion import Controller, defaults
            control = Controller(mouse, defaults(), test=True)
        start = time.monotonic()
        last = -1
        level = None
        while time.monotonic()-start < seconds:
            entry = frames.get(timeout=4)
            if isinstance(entry, Exception):
                raise entry
            switches, points = entry
            t = time.monotonic()
            if '--filter' in sys.argv:
                desired = [100, 85, 60, 45, 30, 100][min(5,int((t-start)/2))]
                if level != desired:
                    source.command(desired)
                    level = desired
                    print("threshold",level)
            summary["frames"] += 1
            summary["detected"] += int(bool(points))
            summary["switch_%s" % switches] += 1
            before = mouse.pos()
            target = control.update(t, switches, points) if drive else None
            after = mouse.pos()
            if target and before != after and target == after:
                summary["readback"] += 1
                summary["travel"] += abs(before[0]-after[0])+abs(before[1]-after[1])
            if t-start-last >= .5 or (summary['frames'] < 4):
                print(round(t-start, 2), switches, len(points), points[:3], before, target, after, flush=True)
                last = t-start
        print('SmartNAV at end of capture', win.vendor())
        print(dict(summary), 'elapsed', round(time.monotonic()-start, 2), flush=True)
        if drive and not summary['readback'] and '--synthetic' in sys.argv:
            # Separate injected reference inputs. Keep real camera statistics untouched.
            print("SYNTHETIC INPUT ONLY")
            old = mouse.pos()
            control.reset()
            control.block = -1
            try:
                hits = 0
                for i in range(60):
                    t = time.monotonic()
                    before = mouse.pos()
                    x = 320+(i if i<30 else 60-i)*(.5 if old[0]>150 else -.5)
                    target = control.update(t,12,[(x,240,25)])
                    actual = mouse.pos()
                    if target and target==actual and before!=actual:
                        hits+=1
                    if i%10==0:
                        print(i,x,before,target,actual)
                    time.sleep(.01)
                print("synthetic readbacks",hits)
            finally:
                mouse.move(*old)
                print("returned",mouse.pos())
    finally:
        try:
            if source:
                source.close()
                print("camera exit", source.p.returncode, flush=True)
        finally:
            if original:
                win.restore()
                print("restored", win.vendor(), flush=True)


if __name__ == '__main__':
    run(12 if '--move' in sys.argv else 5, '--move' in sys.argv)
