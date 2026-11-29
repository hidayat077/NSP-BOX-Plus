"""Headless checks for the Android bridge (no Kivy, no device required)."""
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import bridge  # noqa: E402
import storage  # noqa: E402
from PIL import Image  # noqa: E402


class BridgeTests(unittest.TestCase):
    def setUp(self):
        scratch = HERE.parent / "test-work"
        scratch.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="android-", dir=scratch)
        self.root = Path(self.tmp.name)
        self.game = self.root / "Example Game [0400111122220000]" / "updates" / "65536"
        (self.game / "exefs").mkdir(parents=True)
        (self.game / "romfs").mkdir(parents=True)
        npdm = bytearray(0x100)
        npdm[:4] = b"META"
        struct.pack_into("<II", npdm, 0x70, 0x80, 0x80)
        npdm[0x80:0x84] = b"ACI0"
        struct.pack_into("<Q", npdm, 0x90, 0x0400111122220000)
        (self.game / "exefs/main.npdm").write_bytes(npdm)
        (self.game / "exefs/main").write_bytes(b"NSO0" + bytes(128))
        (self.game / "romfs/hello.bin").write_bytes(b"hello" * 64)
        self.art = self.root / "art.png"
        Image.new("RGB", (400, 300), (20, 90, 180)).save(self.art)

    def tearDown(self):
        self.tmp.cleanup()

    def test_scan_game(self):
        if not bridge.HAS_GAME:
            self.skipTest('Game packaging is not shipped in the extraction-only APK')
        result = bridge.scan_game(str(self.game.parent.parent), notify=lambda *a: None)
        self.assertEqual(len(result["snapshots"]), 1)
        self.assertEqual(result["snapshots"][0]["title_id"], "0400111122220000")
        self.assertEqual(result["snapshots"][0]["version"], 65536)

    def test_build_game(self):
        if not bridge.HAS_GAME:
            self.skipTest('Game packaging is not shipped in the extraction-only APK')
        output = self.root / "Game.nsp"
        report = bridge.build_game(
            str(self.game.parent.parent), 0, str(output), "Android Test", "1.0",
            artwork=str(self.art), notify=lambda *a: None,
        )
        self.assertTrue(output.is_file())
        self.assertTrue(report["verified"])
        self.assertEqual(report["title_id"], "0400111122220000")

    def test_job_reports_progress_and_result(self):
        def work(cancel=None, notify=None):
            notify("Working", 50)
            return {"ok": True}

        job = bridge.Job(work)
        seen = []
        deadline = time.time() + 5
        while not job.done and time.time() < deadline:
            seen += job.drain()
            time.sleep(0.01)
        seen += job.drain()
        self.assertTrue(job.done)
        self.assertIsNone(job.error)
        self.assertEqual(job.result, {"ok": True})
        self.assertIn(("progress", "Working", 50.0), seen)
        self.assertIn(("done", None, 100), seen)

    def test_job_reports_error(self):
        def work(cancel=None, notify=None):
            raise ValueError("boom")

        job = bridge.Job(work)
        seen = []
        deadline = time.time() + 5
        while not job.done and time.time() < deadline:
            seen += job.drain()
            time.sleep(0.01)
        seen += job.drain()
        self.assertIsInstance(job.error, ValueError)
        self.assertTrue(any(e[0] == "error" for e in seen))

    def test_nup_output_is_available(self):
        if not bridge.HAS_EXTRACT:
            self.skipTest('Extraction module is not available')
        import nsp_extract
        import nup_tools

        self.assertTrue(callable(nsp_extract.nsp_to_nup))
        self.assertTrue(callable(nup_tools.metadata_for))

    def test_core_copy_has_no_ui_imports(self):
        core = HERE / "app_core"
        if not core.is_dir():
            self.skipTest("app_core/ not generated; run prepare_build.py")
        for path in core.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("tkinter", text, path.name)
            self.assertNotIn("PySide6", text, path.name)
            self.assertNotIn("ImageTk", text, path.name)

    def test_output_path_forces_suffix(self):
        out = storage.output_path(str(self.root), "My Game", ".nup")
        self.assertEqual(out, str(self.root / "My Game.nup"))


if __name__ == "__main__":
    unittest.main()
