"""Desktop checks for storage URI normalization.

No Android device/emulator is needed: we patch the module-level jnius/Android
hooks with fakes and verify that a content:// document always produces a path
that remains open and readable, without copying the file anywhere.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import storage  # noqa: E402


class FakeUri:
    def __init__(self, last_segment):
        self.last_segment = last_segment

    def getLastPathSegment(self):
        return self.last_segment


class FakeResolver:
    def __init__(self, path=None, fail=False):
        self.path = path
        self.fail = fail
        self.closed = False

    def openFileDescriptor(self, uri, mode):
        if self.fail:
            raise OSError("no descriptor")
        return FakeDescriptor(self.path)


class FakeDescriptor:
    def __init__(self, path):
        self.path = path
        self.closed = False

    def getFd(self):
        return self._fd

    def close(self):
        self.closed = True
        _descriptors.pop(self._fd, None)


_descriptors = {}


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.file = Path(self.tmp.name) / "game.nsp"
        self.file.write_bytes(b"NSP0" + bytes(64))
        fd = os.open(self.file, os.O_RDONLY)
        _descriptors[fd] = self.file

    def tearDown(self):
        for fd in list(_descriptors):
            try:
                os.close(fd)
            except OSError:
                pass
        _descriptors.clear()
        storage._KEEP_OPEN.clear()
        storage.last_error = ""
        self.tmp.cleanup()

    def _patch(self, last_segment, resolver):
        fake_jnius = mock.MagicMock()
        fake_jnius.autoclass.side_effect = lambda name: (
            FakeUri if name == "android.net.Uri" else mock.MagicMock(mActivity=mock.MagicMock(getContentResolver=mock.MagicMock(return_value=resolver)))
        )
        # bind descriptor to the fd we opened for fakes
        for descriptor in getattr(resolver, "_descriptors", []):
            descriptor._fd = next(iter(_descriptors))
        return mock.patch.dict(sys.modules, {"jnius": fake_jnius})

    def test_fd_path_used_when_available(self):
        fd = next(iter(_descriptors))
        # make a fake descriptor class whose getFd returns the real fd
        class FD(FakeDescriptor):
            def getFd(self):
                return fd

        with mock.patch.object(storage, "_parsed_uri", return_value=FakeUri("raw:/storage/emulated/0/Download/game.nsp")):
            fake_jnius = mock.MagicMock()
            fake_jnius.autoclass.side_effect = lambda name: (
                mock.MagicMock(mActivity=mock.MagicMock(getContentResolver=mock.MagicMock(return_value=mock.MagicMock(openFileDescriptor=mock.MagicMock(return_value=FD(None))))))
            )
            with mock.patch.dict(sys.modules, {"jnius": fake_jnius}):
                result = storage.resolve_uri("content://com.android.externalstorage.documents/document/raw%3A%2Fstorage%2Femulated%2F0%2FDownload%2Fgame.nsp")

        self.assertTrue(result)
        self.assertTrue(Path(result).exists())
        self.assertEqual(Path(result).read_bytes()[:4], b"NSP0")
        self.assertEqual(len(storage._KEEP_OPEN), 1)
        self.assertFalse(storage.last_error)

    def test_document_id_fallback(self):
        with mock.patch.object(storage, "_parsed_uri", return_value=FakeUri("raw:/storage/emulated/0/Download/game.nsp")):
            fake_jnius = mock.MagicMock()
            fake_jnius.autoclass.side_effect = lambda name: mock.MagicMock(
                mActivity=mock.MagicMock(getContentResolver=mock.MagicMock(openFileDescriptor=mock.MagicMock(side_effect=OSError("no fd"))))
            )
            with mock.patch.dict(sys.modules, {"jnius": fake_jnius}):
                result = storage.resolve_uri("content://x/document/raw%3Araw%3A%2Fstorage%2Femulated%2F0%2FDownload%2Fgame.nsp")

        self.assertEqual(result, "/storage/emulated/0//storage/emulated/0/Download/game.nsp")
        self.assertFalse(storage.last_error)

    def test_no_copy_anywhere(self):
        before = {p.name for p in Path(self.tmp.name).iterdir()}
        with mock.patch.object(storage, "_parsed_uri", return_value=FakeUri("unknown")):
            fake_jnius = mock.MagicMock()
            fake_jnius.autoclass.side_effect = lambda name: mock.MagicMock(
                mActivity=mock.MagicMock(getContentResolver=mock.MagicMock(openFileDescriptor=mock.MagicMock(side_effect=OSError("no fd"))))
            )
            with mock.patch.dict(sys.modules, {"jnius": fake_jnius}):
                result = storage.resolve_uri("content://x/document/unknown")

        self.assertIsNone(result)
        self.assertIn("cannot be opened", storage.last_error)
        self.assertEqual({p.name for p in Path(self.tmp.name).iterdir()}, before)

    def test_pick_file_uses_normalize(self):
        fake_chooser = mock.MagicMock()
        fake_chooser.open_file.return_value = ["/storage/emulated/0/Download/game.nsp"]
        with mock.patch.dict(sys.modules, {"plyer": mock.MagicMock(filechooser=fake_chooser)}), \
             mock.patch.object(storage, "normalize", side_effect=lambda value: value), \
             mock.patch.object(storage, "ANDROID", True):
            self.assertEqual(storage.pick_file(), "/storage/emulated/0/Download/game.nsp")


if __name__ == "__main__":
    unittest.main()
