import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import updates as u


class UpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name, value in [('ROOT', self.root), ('FILES', ['a.py', 'b.py'])]:
            stub = patch.object(u, name, value)
            stub.start()
            self.addCleanup(stub.stop)
        for name in u.FILES:
            (self.root/name).write_bytes(b'old = True\n')
        self.old = u.snapshot()
        self.new = dict.fromkeys(u.FILES, u.blob(b'new = True\n'))
        self.target = u.Update('a'*40, self.old, self.new, False)

    def remote(self, url, limit=None):
        if '/commits?' in url:
            return json.dumps([{'sha': c*40, 'commit': {'tree': {'sha': c*40}}}
                               for c in 'ab']).encode()
        if '/git/trees/' in url:
            files = self.new if url.endswith('a'*40) else self.old
            return json.dumps({'sha': url.split('/')[-1], 'truncated': False,
                               'tree': [{'mode': '100644', 'path': n, 'sha': s}
                                        for n, s in files.items()]}).encode()
        self.assertTrue(url.endswith('/zip/' + self.target.commit))
        buf = io.BytesIO()
        with ZipFile(buf, 'w') as z:
            for n in u.FILES + ['../profiles.json']:
                z.writestr('huga-mouse-' + self.target.commit + '/' + n, b'new = True\n')
        return buf.getvalue()

    def test_update_and_recheck(self):
        profile = self.root/'profiles.json'
        profile.write_bytes(b'private')
        with patch.object(u, 'fetch', self.remote):
            self.assertEqual(u.check(), self.target)
            u.install(self.target)
            self.assertIsNone(u.check())
        self.assertEqual(profile.read_bytes(), b'private')
        self.assertEqual(next(self.root.glob('.huga-backup-*/a.py')).read_bytes(), b'old = True\n')

    def test_local_changes_and_checkout(self):
        with patch.object(u, 'fetch', self.remote):
            (self.root/'.git').touch()
            self.assertTrue(u.check().manual)
            (self.root/'.git').unlink()
            (self.root/'a.py').write_bytes(b'edited')
            self.assertTrue(u.check().manual)
            with self.assertRaises(ValueError):
                u.install(self.target)
            self.assertEqual((self.root/'a.py').read_bytes(), b'edited')

    def test_native_change(self):
        self.new[u.BUILD[0]] = 'c'*40
        with patch.object(u, 'fetch', self.remote):
            self.assertTrue(u.check().manual)

    def test_native_only_change(self):
        (self.root/u.BUILD[0]).write_bytes(b'older native source')
        self.new = dict(self.old)
        self.new[u.BUILD[0]] = 'c'*40
        with patch.object(u, 'fetch', self.remote):
            self.assertTrue(u.check().manual)

    def test_corrupt_download(self):
        self.new['b.py'] = '0'*40
        with patch.object(u, 'fetch', self.remote), self.assertRaises(ValueError):
            u.install(self.target)
        self.assertEqual(u.snapshot(), self.old)

    def test_write_failure_restores_originals(self):
        replace = os.replace
        def fail_second(src, dst):
            if dst.name == 'b.py':
                raise PermissionError()
            replace(src, dst)
        with patch.object(u, 'fetch', self.remote), patch.object(os, 'replace', fail_second):
            with self.assertRaises(PermissionError):
                u.install(self.target)
        self.assertEqual(u.snapshot(), self.old)

    def test_package_is_check_only(self):
        u.write_manifest(self.root/'_huga_version.json')
        with patch.object(u.sys, 'frozen', True, create=True), patch.object(u, 'fetch', self.remote):
            self.assertTrue(u.check().manual)
            with self.assertRaises(ValueError):
                u.install(self.target)
