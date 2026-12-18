"""Manual updates for unpacked Huga Mouse installations."""
from dataclasses import dataclass
import hashlib
import io
import json
import os
import queue
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading
from tkinter import ttk
from urllib.request import Request, urlopen
from zipfile import ZipFile
from language import tr

REPO = 'runarbjorn/huga-mouse'
API = 'https://api.github.com/repos/' + REPO
ROOT = Path(__file__).resolve().parent
COMMON = 'devices.py language.py hugamus.py updates.py panel.py controls.zip hugamus.png motion.py profiles.py smartnav_usb.py click_test.py LICENSE-linuxtrack'
WINDOWS = 'windows.py tray.py nano_motion.py nano_scroll.py nano_smart.py hugamus.ico'
FILES = (COMMON + ' ' + (WINDOWS if os.name == 'nt' else 'x11.py')).split()
BUILD = ('Launcher.cs', 'Camera.cs', 'NanoMotion.cs', 'requirements-usb.txt') if os.name == 'nt' else ('install-linux.sh', '70-hugamus.rules')


@dataclass(frozen=True)
class Update:
    commit: str
    before: dict
    after: dict
    manual: bool


def fetch(url, limit=2_000_000):
    request = Request(url, headers={'User-Agent': 'Huga-Mouse-update'})
    with urlopen(request, timeout=10) as response:
        data = response.read(limit + 1)
        if len(data) > limit or not response.url.startswith('https://'):
            raise ValueError('Unexpected response')
        return data


def sha(value):
    if not re.fullmatch('[0-9a-f]{40}', value):
        raise ValueError('Invalid Git ID')
    return value


def tree(commit):
    tree_id = sha(commit['commit']['tree']['sha'])
    data = json.loads(fetch(f'{API}/git/trees/{tree_id}'))
    if data['truncated'] or data['sha'] != tree_id:
        raise ValueError('Incomplete tree')
    return {item['path']: sha(item['sha']) for item in data['tree']
            if item['mode'] in ('100644', '100755')}


def blob(data):
    return hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()


def snapshot():
    if getattr(sys, 'frozen', False):
        return json.loads((ROOT/'_huga_version.json').read_text(encoding='utf-8'))
    result = {}
    for name in [*FILES, *BUILD]:
        if (ROOT/name).is_file():
            data = (ROOT/name).read_bytes()
            if not name.endswith(('.zip', '.png', '.ico')):
                data = data.replace(b'\r\n', b'\n')
            result[name] = blob(data)
    return result


def write_manifest(path):
    Path(path).write_text(json.dumps(snapshot()), encoding='utf-8')


def check():
    # Match an actual earlier main tree before offering an in-place update.
    history = json.loads(fetch(API + '/commits?sha=main&per_page=10'))
    head = sha(history[0]['sha'])
    latest = tree(history[0])
    before = snapshot()
    after = {name: latest.get(name) for name in [*FILES, *BUILD] if name in FILES or name in before}
    if before == after:
        return None
    manual = Update(head, before, after, True)
    if ((ROOT/'.git').exists() or not all(after.values()) or
            any(n in before and before[n] != latest.get(n) for n in BUILD)):
        return manual
    for commit in history[1:]:
        previous = tree(commit)
        if all(previous.get(name) == before.get(name) for name in FILES):
            new_modules = {n for n in latest.keys() - previous.keys() if n.endswith('.py')}
            if getattr(sys, 'frozen', False) or new_modules or any(previous.get(n) != latest.get(n) for n in BUILD):
                return manual
            return Update(head, before, after, False)
    return manual


def install(update):
    if update.manual or (ROOT/'.git').exists() or getattr(sys, 'frozen', False):
        raise ValueError('Manual update required')
    commit = sha(update.commit)
    data = fetch(f'https://codeload.github.com/{REPO}/zip/{commit}', 16_000_000)
    # Read only known filenames, never extract paths supplied by the archive.
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        stage = Path(tmp)
        changed = [n for n in FILES if update.before.get(n) != update.after[n]]
        with ZipFile(io.BytesIO(data)) as archive:
            for name in changed:
                entry = archive.getinfo(f'huga-mouse-{commit}/{name}')
                if entry.file_size > 8_000_000:
                    raise ValueError('Oversized file')
                content = archive.read(entry)
                if blob(content) != update.after[name]:
                    raise ValueError('Unexpected Git blob')
                if name.endswith('.py'):
                    compile(content, name, 'exec')
                (stage/name).write_bytes(content)
        if snapshot() != update.before or any((ROOT/n).is_symlink() for n in FILES):
            raise ValueError('Local files changed')
        backup = Path(tempfile.mkdtemp(prefix='.huga-backup-', dir=ROOT))
        for name in changed:
            if name in update.before:
                shutil.copy2(ROOT/name, backup/name)
        applied = []
        try:
            for name in changed:
                os.replace(stage/name, ROOT/name)
                applied.append(name)
            if snapshot() != update.after:
                raise ValueError('Incomplete update')
        except Exception:
            for name in reversed(applied):
                if name in update.before:
                    os.replace(backup/name, ROOT/name)
                else:
                    (ROOT/name).unlink()
            raise


class Controls:
    """The settings page is rebuilt when profiles or devices change."""
    def __init__(self, root):
        self.root = root
        self.pending = None
        self.busy = self.installed = False
        self.message = ''

    def build(self, panel, row):
        self.button = ttk.Button(row, command=self.run)
        self.button.pack(side='left')
        self.label = panel.text(panel.tab, '', 13, wraplength=panel.px(415), justify='left')
        self.render()

    def render(self):
        caption = 'Update' if self.pending else 'Check for updates'
        self.button.configure(text=tr(caption), state='disabled' if self.busy or self.installed else 'normal')
        self.label.configure(text=self.message)
        if self.message:
            self.label.pack(anchor='w')

    def run(self):
        if self.busy or self.installed:
            return
        target = self.pending
        self.busy = True
        self.message = tr('Updating…' if target else 'Checking GitHub…')
        self.render()
        result = queue.SimpleQueue()

        def worker():
            try:
                result.put((True, install(target) if target else check()))
            except Exception:
                result.put((False, None))

        def poll():
            if result.empty():
                self.root.after(100, poll)
                return
            ok, self.pending = result.get()
            self.busy = False
            if not ok:
                self.message = tr('Update failed. Check files and try again.' if target else 'Could not check GitHub. Try again later.')
            elif target:
                self.installed = True
                self.message = tr('Updated. Quit and reopen when ready.')
            elif self.pending is None:
                self.message = tr('Huga Mouse is up to date.')
            elif self.pending.manual:
                message = ('GitHub differs (%s). A signed package is required.' if getattr(sys, 'frozen', False)
                           else 'GitHub differs (%s). Update manually.')
                self.message = tr(message) % self.pending.commit[:8]
                self.pending = None
            else:
                self.message = tr('Update available · %s') % self.pending.commit[:8]
            self.render()

        # Finish any file replacement even if the window closes.
        threading.Thread(target=worker, daemon=target is None).start()
        self.root.after(100, poll)
