"""HeadMouse Nano movement settings for the optional Windows backend."""
import json
from pathlib import Path
import subprocess
import sys

from language import tr
import profiles


HELPER = Path(__file__).parent / 'Nano movement' / 'NanoMotion.exe'
FILE = profiles.BASE / 'nano-movement.json'


def smart_enabled():
    try:
        return (profiles.BASE/'smart-enabled.txt').read_text().strip()=='1'
    except OSError:
        return False


def remember_smart(enabled):
    profiles.BASE.mkdir(parents=True,exist_ok=True)
    (profiles.BASE/'smart-enabled.txt').write_text('1' if enabled else '0')


def startup(action='status'):
    if getattr(sys, 'frozen', False):
        raise OSError(tr('Could not check Windows startup.'))
    proc=command('startup', action)
    try:
        proc.wait(timeout=4)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise OSError(tr('Could not check Windows startup.'))
    state=result(proc)
    if state=='other':
        raise OSError(tr('Another copy of Huga Mouse already starts at sign-in.'))
    if state not in ('on','off') or action not in ('status',state):
        raise OSError(tr('Could not check Windows startup.'))
    return state=='on'


def saved():
    try:
        values = json.loads(FILE.read_text(encoding='utf-8'))
        gain, smoothing = values[:2]
        jitter = values[2] if len(values)==3 and type(values[2]) is int else 0
        if type(gain) is int and type(smoothing) is int and 50<=gain<=300 and 0<=smoothing<=100 and 0<=jitter<=80:
            return gain, smoothing, jitter
    except (OSError, ValueError, TypeError):
        pass
    return None


def save(gain, smoothing, jitter=0):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = FILE.with_suffix('.tmp')
    temporary.write_text(json.dumps([gain, smoothing, jitter]), encoding='utf-8')
    temporary.replace(FILE)


def command(*args):
    return subprocess.Popen([str(HELPER), *map(str, args)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace',
                            creationflags=subprocess.CREATE_NO_WINDOW)


def result(process):
    stdout, stderr = process.communicate()
    if process.returncode == 2:
        raise OSError(tr('HeadMouse Nano is disconnected.'))
    if process.returncode:
        raise OSError(stderr.strip() or tr('Could not apply HeadMouse Nano settings.'))
    return stdout.strip()
