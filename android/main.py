"""NSP Box for Android - Kivy front-end for the shared Python core.

Run with:  python main.py            (desktop, uses ../src for the core)
           buildozer android debug   (APK from app_core/, see build.sh)

The desktop Tk interface, shell drag-and-drop and the Windows emulator patch
are deliberately not part of this app. See README.md for the limitations.
"""
import json
from pathlib import Path

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.checkbox import CheckBox
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.progressbar import ProgressBar
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.tabbedpanel import TabbedPanel, TabbedPanelItem
from kivy.uix.textinput import TextInput

import bridge
import storage
from bridge import Job

BG = (0.09, 0.10, 0.13, 1)
PANEL = (0.14, 0.16, 0.20, 1)
TEXT = (0.90, 0.92, 0.96, 1)
MUTED = (0.62, 0.67, 0.75, 1)
ACCENT = (0.30, 0.58, 0.95, 1)


def field(text="", hint="", multiline=False):
    return TextInput(
        text=str(text or ""), hint_text=hint, multiline=multiline,
        size_hint_y=None, height=dp(multiline and 90 or 42),
        font_size=sp(14), foreground_color=TEXT, cursor_color=ACCENT,
        background_color=PANEL, padding=(dp(10), dp(10)),
    )


class FormTab(BoxLayout):
    """Scrollable two-column form with a row of action buttons at the bottom."""

    def __init__(self, app, **kwargs):
        super().__init__(orientation="vertical", spacing=dp(6), padding=dp(8), **kwargs)
        self.app = app
        self.scroll = ScrollView(size_hint=(1, 1), bar_width=dp(4))
        self.grid = GridLayout(cols=2, size_hint_y=None, spacing=dp(6), padding=dp(4))
        self.grid.bind(minimum_height=self.grid.setter("height"))
        self.scroll.add_widget(self.grid)
        self.add_widget(self.scroll)
        self.actions = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(6))
        self.add_widget(self.actions)

    def add_row(self, label, widget):
        caption = Label(
            text=label, halign="left", valign="middle", color=MUTED,
            font_size=sp(13), size_hint_y=None, height=dp(42),
        )
        caption.bind(width=lambda instance, width: setattr(instance, "text_size", (width, None)))
        self.grid.add_widget(caption)
        self.grid.add_widget(widget)
        return widget

    def add_field(self, label, text="", hint=""):
        return self.add_row(label, field(text, hint))

    def add_path(self, label, kind, title, default=""):
        value = field(default, hint=f"{kind}: type a path or use Browse")
        browse = Button(text="Browse", size_hint_x=None, width=dp(90), font_size=sp(13))
        browse.bind(on_press=lambda *a: self._browse(value, kind, title))
        box = BoxLayout(orientation="horizontal", spacing=dp(4), size_hint_y=None, height=dp(42))
        box.add_widget(value)
        box.add_widget(browse)
        return self.add_row(label, box)

    def add_check(self, label, checked=True):
        return self.add_row(label, CheckBox(active=checked, size_hint_x=None, width=dp(44)))

    def add_spinner(self, label, values):
        spinner = Spinner(text=values[0], values=values, size_hint_y=None, height=dp(42),
                          font_size=sp(14), background_color=PANEL, color=TEXT)
        return self.add_row(label, spinner)

    def add_button(self, text, callback):
        button = Button(text=text, font_size=sp(14), background_color=ACCENT)
        button.bind(on_press=lambda *a: callback())
        self.actions.add_widget(button)
        return button

    def _browse(self, target, kind, title):
        chosen = storage.pick_folder(title) if kind == "folder" else storage.pick_file(title)
        if chosen:
            target.text = chosen
            self.app.status("Selected: " + chosen)
        elif storage.last_error:
            self.app.status(storage.last_error)


class GameTab(FormTab):
    def __init__(self, app, **kwargs):
        super().__init__(app, **kwargs)
        self.folder = self.add_path("Game dump folder", "folder", "Select game dump folder")
        self.add_button("1. Scan", self.scan)
        self.picker = self.add_spinner("Snapshot", ["Scan first"])
        self.title = self.add_field("Title (optional)", hint="Leave blank to use detected title")
        self.version = self.add_field("Display version (optional)", hint="Leave blank to use NACP value")
        self.artwork = self.add_path("Cover artwork (optional)", "file", "Select cover image")
        self.output_dir = self.add_path("Output folder", "folder", "Choose output folder",
                                        str(storage.default_output_dir()))
        self.filename = self.add_field("Output filename", "Game.nsp")
        self.verify = self.add_check("Verify output", True)
        self.package_folder = self.add_check("Package folder output", False)
        self.add_button("2. Build NSP", self.build)

    def scan(self):
        if not storage.normalize(self.folder.text):
            self.app.status("Choose a game dump folder first")
            return
        if self.app.run_job(lambda **kw: bridge.scan_game(storage.normalize(self.folder.text), **kw),
                            self.on_scan):
            self.app.status("Scanning for complete snapshots…", 1)

    def on_scan(self, result):
        snapshots = result["snapshots"]
        self.picker.values = [s["title"] + " · v" + str(s["version"]) + " · " + s["title_id"] for s in snapshots] or ["None found"]
        self.picker.text = self.picker.values[0]
        self._snapshots = snapshots
        self.app.status(f"Found {len(snapshots)} snapshot(s)")

    def build(self):
        index = getattr(self, "_snapshots", None)
        if not index:
            self.app.status("Scan the folder first")
            return
        chosen = self.picker.values.index(self.picker.text)
        output = storage.output_path(self.output_dir.text, self.filename.text)
        folder = storage.normalize(self.folder.text)
        artwork = storage.normalize(self.artwork.text) or None
        self.app.run_job(
            lambda **kw: bridge.build_game(
                folder, chosen, output, self.title.text.strip(), self.version.text.strip(),
                artwork=artwork, verify=self.verify.active,
                package_folder=self.package_folder.active, **kw),
        )


class DlcTab(FormTab):
    def __init__(self, app, **kwargs):
        super().__init__(app, **kwargs)
        self.folder = self.add_path("DLC dump folder", "folder", "Select DLC folder")
        self.add_button("1. Scan", self.scan)
        self.picker = self.add_spinner("DLC snapshot", ["Scan first"])
        self.base = self.add_path("Base game NSP (optional)", "file", "Select base game NSP")
        self.output_dir = self.add_path("Output folder", "folder", "Choose output folder",
                                        str(storage.default_output_dir()))
        self.filename = self.add_field("Output filename", "DLC.nsp")
        self.verify = self.add_check("Verify output", True)
        self.add_button("2. Build DLC", self.build)

    def scan(self):
        if not storage.normalize(self.folder.text):
            self.app.status("Choose a DLC folder first")
            return
        if self.app.run_job(lambda **kw: bridge.scan_dlc(storage.normalize(self.folder.text), **kw),
                            self.on_scan):
            self.app.status("Scanning DLC…", 1)

    def on_scan(self, result):
        snapshots = result["snapshots"]
        self.picker.values = [s["label"] + " · " + s["title_id"] + " · v" + str(s["version"]) for s in snapshots] or ["None found"]
        self.picker.text = self.picker.values[0]
        self._snapshots = snapshots
        self.app.status(f"Found {len(snapshots)} DLC snapshot(s)")

    def build(self):
        if not getattr(self, "_snapshots", None):
            self.app.status("Scan the folder first")
            return
        chosen = self.picker.values.index(self.picker.text)
        self.app.run_job(lambda **kw: bridge.build_dlc(
            storage.normalize(self.folder.text), chosen,
            storage.output_path(self.output_dir.text, self.filename.text),
            base_game=storage.normalize(self.base.text), verify=self.verify.active, **kw))


class NupTab(FormTab):
    MODES = ("Folder -> NUP", "NSP -> NUP", "NUP -> NSP", "Inspect NUP")

    def __init__(self, app, **kwargs):
        super().__init__(app, **kwargs)
        self.mode = self.add_spinner("Operation", self.MODES)
        self.source = self.add_path("Source folder/file", "dynamic", "Select source")
        self.title = self.add_field("Title override (optional)")
        self.output_dir = self.add_path("Output folder", "folder", "Choose output folder",
                                        str(storage.default_output_dir()))
        self.filename = self.add_field("Output filename", "Game.nup")
        self.latest = self.add_check("Latest snapshot only / verify", True)
        self.add_button("Start", self.start)

    def _browse(self, target, kind, title):
        chosen = (storage.pick_folder(title) if self.mode.text == self.MODES[0]
                  else storage.pick_file(title))
        if chosen:
            target.text = chosen
            self.app.status("Selected: " + chosen)
        elif storage.last_error:
            self.app.status(storage.last_error)

    def start(self):
        source = storage.normalize(self.source.text)
        if not source:
            self.app.status("Choose a source folder or file first")
            return
        mode = self.mode.text
        if mode == self.MODES[0]:
            job = lambda **kw: bridge.pack_nup(
                source, storage.output_path(self.output_dir.text, self.filename.text, ".nup"),
                title=self.title.text.strip(), latest=self.latest.active, **kw)
        elif mode == self.MODES[1]:
            job = lambda **kw: bridge.nsp_to_nup(
                source, storage.output_path(self.output_dir.text, self.filename.text, ".nup"), **kw)
        elif mode == self.MODES[2]:
            job = lambda **kw: bridge.nup_to_nsp(
                source, storage.output_path(self.output_dir.text, self.filename.text, ".nsp"), **kw)
        else:
            job = lambda **kw: bridge.inspect_nup(source, verify=self.latest.active, **kw)
        self.app.run_job(job)


class ExtractTab(FormTab):
    def __init__(self, app, **kwargs):
        super().__init__(app, **kwargs)
        self.add_row("Note", Label(
            text="Extracts encrypted NSPs. Keys and full dumps are large; expect slow runs on phones.",
            color=MUTED, font_size=sp(12), size_hint_y=None, height=dp(60)))
        self.source = self.add_path("Encrypted NSP", "file", "Select NSP")
        self.update = self.add_path("Update NSP (optional)", "file", "Select update NSP")
        self.prod = self.add_path("Prod keys (optional)", "file", "Select prod.keys")
        self.title_keys = self.add_path("Title keys (optional)", "file", "Select title.keys")
        self.output_dir = self.add_path("Output folder", "folder", "Choose output folder",
                                        str(storage.default_output_dir()))
        self.format = self.add_spinner("Output type", ("Folder", "NUP"))
        self.filename = self.add_field("Output name", "ExtractedGame")
        self.add_button("Extract", self.start)

    def start(self):
        source = storage.normalize(self.source.text)
        if not source:
            self.app.status("Choose an NSP first")
            return
        directory = storage.normalize(self.output_dir.text) or str(storage.default_output_dir())
        if self.format.text == "NUP":
            output = storage.output_path(directory, self.filename.text, ".nup")
        else:
            output = str(Path(directory) / (Path(self.filename.text).name or "ExtractedGame"))
        self.app.run_job(lambda **kw: bridge.extract_nsp(
            source, output, mode=self.format.text,
            update=storage.normalize(self.update.text),
            prod_keys=storage.normalize(self.prod.text),
            title_keys=storage.normalize(self.title_keys.text), **kw))


class LogTab(FormTab):
    def __init__(self, app, log, **kwargs):
        super().__init__(app, **kwargs)
        self.remove_widget(self.actions)
        self.grid.add_widget(Label(text="Progress and result details", color=MUTED, font_size=sp(13)))
        self.grid.add_widget(Label(text="", size_hint_y=None, height=dp(1)))
        view = ScrollView(size_hint=(1, 1))
        view.add_widget(log)
        self.add_widget(view)


class NSPBoxApp(App):
    title = "NSP Box"

    def build(self):
        if hasattr(Window, "softinput_mode"):
            Window.softinput_mode = "below_target"
        self.job = None
        self.on_success = None
        self.log_widget = field("", multiline=True)
        self.log_widget.read_only = True
        root = BoxLayout(orientation="vertical", padding=dp(4), spacing=dp(4))
        self.tabs = TabbedPanel(do_default_tab=False, tab_height=dp(46))
        # Extraction-only build: every other module is optional and absent
        # from this APK, so only show the Extract tab when it is available.
        tabs = []
        if bridge.HAS_EXTRACT:
            tabs.append(("Extract", ExtractTab(self)))
        tabs.append(("Log", LogTab(self, self.log_widget)))
        for tab in tabs:
            item = TabbedPanelItem(text=tab[0])
            item.content = tab[1]
            self.tabs.add_widget(item)
        root.add_widget(self.tabs)
        footer = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(86), spacing=dp(2))
        self.status_label = Label(text="Ready", color=TEXT, font_size=sp(13),
                                  size_hint_y=None, height=dp(24), halign="left")
        self.status_label.bind(width=lambda i, w: setattr(i, "text_size", (w, None)))
        self.progress = ProgressBar(max=100, value=0, size_hint_y=None, height=dp(22))
        cancel = Button(text="Cancel", size_hint_y=None, height=dp(38), font_size=sp(13))
        cancel.bind(on_press=self.cancel)
        footer.add_widget(self.status_label)
        footer.add_widget(self.progress)
        footer.add_widget(cancel)
        root.add_widget(footer)
        return root

    def status(self, message, percent=None):
        self.status_label.text = str(message)
        if percent is not None:
            self.progress.value = max(0, min(100, float(percent)))

    def log(self, message):
        self.log_widget.text += str(message) + "\n"
        self.log_widget.cursor = (0, len(self.log_widget.text))

    def run_job(self, function, on_success=None):
        if self.job is not None and not self.job.done:
            self.status("A job is already running")
            return False
        self.job = Job(function)
        self.on_success = on_success
        Clock.schedule_interval(self._poll, 0.1)
        return True

    def cancel(self, *args):
        if self.job is not None and not self.job.done:
            self.job.request_cancel()
            self.status("Cancelling…")

    def _poll(self, dt):
        if self.job is None:
            return
        for kind, message, percent in self.job.drain():
            if kind == "progress":
                self.status(message, percent)
                self.log(f"[{percent:5.1f}%] {message}")
            elif kind == "error":
                self.status("Error: " + message)
                self.log("ERROR: " + message)
            elif kind == "done":
                Clock.unschedule(self._poll)
                if self.job.error is None:
                    if self.on_success is not None:
                        self.on_success(self.job.result)
                    if self.job.result is not None:
                        self.log(json.dumps(self.job.result, indent=2, ensure_ascii=False, default=str))
                    self.status("Done", 100)
                else:
                    self.status("Failed: " + str(self.job.error))
        if self.job.done and not self.job.events.qsize():
            Clock.unschedule(self._poll)


if __name__ == "__main__":
    NSPBoxApp().run()
