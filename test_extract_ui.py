"""UI checks for the NSP extract/convert panel."""
from pathlib import Path
import sys, tempfile, time, unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).parent / 'src'))
from app import App
from extract_panel import MODES, DLC_NUP_MODE
from test_nsp_extract import encrypted_dlc_nsp, encrypted_nsp
import nup_format


class ExtractInterfaceTests(unittest.TestCase):
    def setUp(self):
        scratch = Path(__file__).parent / 'test-work'
        scratch.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.root = Path(self.tmp.name)
        self.app = App(show_startup=False, preferences_path=self.root / 'prefs.json')
        self.errors = []
        self.app.report_callback_exception = lambda *a: self.errors.append(a)
        self.app.show_tab('extract')
        self.pump(.3)

    def tearDown(self):
        self.app.close()
        self.tmp.cleanup()

    def pump(self, seconds=.04):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.update()
            time.sleep(.005)

    def until(self, condition):
        end = time.monotonic() + 20
        while not condition() and time.monotonic() < end:
            self.pump()
        self.assertTrue(condition())

    def test_custom_output_folder_is_not_reset_by_source_or_mode_changes(self):
        p = self.app.extract_panel
        source = self.root / 'Game.nsp'
        source.write_bytes(b'x')
        p.input.set(str(source))
        self.pump()
        chosen = self.root / 'Elsewhere'
        chosen.mkdir()
        with patch('extract_panel.native_dialog.ask_directory', return_value=str(chosen)):
            p.pick_output()
        self.assertEqual(p.output.get(), str(chosen / 'Game-extracted'))

        other = self.root / 'Other.nsp'
        other.write_bytes(b'x')
        p.input.set(str(other))
        self.pump()
        self.assertEqual(p.output.get(), str(chosen / 'Other-extracted'))

        p.mode.set(MODES[1])
        self.pump()
        self.assertEqual(p.output.get(), str(chosen / 'Other.nup'))
        self.assertFalse(self.errors)

    def test_dlc_nsp_to_nup_without_base_in_main_field(self):
        nsp, romfs, prod = encrypted_dlc_nsp(self.root)
        p = self.app.extract_panel
        p.input.set(str(nsp))
        p.prod_keys.set(str(prod))
        p.mode.set(MODES[1])
        self.pump()
        output = Path(p.output.get())
        self.assertEqual(output.suffix.lower(), '.nup')
        p.start()
        self.until(lambda: not p.busy)
        self.assertIn('NUP ready', p.status.get())
        self.assertTrue(output.is_file())
        with nup_format.Archive(output) as archive:
            self.assertEqual(len(archive.packages), 1)
            self.assertEqual(archive.packages[0].kind, 2)
            self.assertFalse(archive.packages[0].title_id & 0x1fff == 0)
            archive.verify()
        folder = self.root / 'from-nup'
        nup_format.extract(output, folder)
        self.assertEqual(next(folder.rglob('costume.bin')).read_bytes(),
                         (romfs / 'costume.bin').read_bytes())
        self.assertFalse(self.errors)

    def test_base_nsp_conversion_still_works(self):
        nsp, _, _, prod = encrypted_nsp(self.root)
        p = self.app.extract_panel
        p.input.set(str(nsp))
        p.prod_keys.set(str(prod))
        p.mode.set(MODES[1])
        self.pump()
        output = Path(p.output.get())
        p.start()
        self.until(lambda: not p.busy)
        self.assertIn('NUP ready', p.status.get())
        self.assertTrue(output.is_file())
        self.assertFalse(self.errors)

    def test_dlc_nsp_to_nup_from_dlc_field_and_dedicated_mode(self):
        nsp, romfs, prod = encrypted_dlc_nsp(self.root)
        p = self.app.extract_panel
        p.dlc_paths.set(str(nsp))
        p.prod_keys.set(str(prod))
        p.mode.set(DLC_NUP_MODE)
        self.pump()
        output = Path(p.output.get())
        self.assertEqual(output.suffix.lower(), '.nup')
        p.start()
        self.until(lambda: not p.busy)
        self.assertTrue(output.is_file(), p.status.get())
        with nup_format.Archive(output) as archive:
            self.assertEqual([pkg.kind for pkg in archive.packages], [2])
            archive.verify()
        self.assertFalse(self.errors)

    def test_verify_checkbox_state_by_mode_and_forwards_skip(self):
        nsp, _, _, prod = encrypted_nsp(self.root)
        p = self.app.extract_panel
        self.assertTrue(p.verify.get())
        self.assertFalse(p.verify_check.enabled)

        p.mode.set(MODES[1])
        self.pump()
        self.assertTrue(p.verify_check.enabled)

        p.mode.set(MODES[2])
        self.pump()
        self.assertFalse(p.verify_check.enabled)

        p.mode.set(DLC_NUP_MODE)
        self.pump()
        self.assertTrue(p.verify_check.enabled)

        p.input.set(str(nsp))
        p.prod_keys.set(str(prod))
        p.mode.set(MODES[1])
        p.verify.set(False)
        self.pump()
        output = Path(p.output.get())
        with patch.object(nup_format.Archive, 'verify', side_effect=AssertionError('verify must not run')):
            p.start()
            self.until(lambda: not p.busy)
        self.assertIn('verification skipped', p.status.get())
        self.assertTrue(output.is_file())
        with nup_format.Archive(output) as archive:
            self.assertTrue(archive.verify()['verified'])
        self.assertFalse(self.errors)


if __name__ == '__main__':
    unittest.main()
