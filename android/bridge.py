"""Bridge from the Kivy UI to the UI-free packaging core.

Every operation runs on a daemon thread. The UI polls ``Job.drain()`` from a
Kivy Clock callback, so no core code ever touches a widget from a worker.
"""
from pathlib import Path
import queue
import sys
import threading
import traceback

_HERE = Path(__file__).resolve().parent
_CORE = _HERE / "app_core"
sys.path.insert(0, str(_CORE if _CORE.is_dir() else _HERE.parent / "src"))

# This APK ships only nsp_extract.py. Packaging modules are optional imports so
# a missing module just hides its feature instead of crashing the app.
try:
    import engine  # noqa: E402
    HAS_GAME = True
except Exception:
    engine = None
    HAS_GAME = False

try:
    import dlc  # noqa: E402
    HAS_DLC = True
except Exception:
    dlc = None
    HAS_DLC = False

try:
    import nup_tools as tools  # noqa: E402
    HAS_NUP = True
except Exception:
    tools = None
    HAS_NUP = False

try:
    import nsp_extract  # noqa: E402
    HAS_EXTRACT = True
except Exception:
    nsp_extract = None
    HAS_EXTRACT = False


def _require(module, label):
    if module is None:
        raise RuntimeError(f'{label} is not available in this APK build.')
    return module


class Job:
    """One cancellable background operation with a queue of UI events."""

    def __init__(self, function, *args, **kwargs):
        self.events = queue.Queue()
        self.cancel = threading.Event()
        self.result = None
        self.error = None
        self.done = False

        def notify(message, percent=None):
            self.events.put(("progress", str(message), float(percent or 0)))

        def run():
            try:
                self.result = function(*args, cancel=self.cancel, notify=notify, **kwargs)
            except Exception as exc:  # surfaced in the UI, never crashes the thread
                self.error = exc
                self.events.put(("error", str(exc), 0))
                traceback.print_exc()
            finally:
                self.done = True
                self.events.put(("done", None, 100))

        threading.Thread(target=run, daemon=True, name="nsp-box-job").start()

    def drain(self):
        """Return all queued (kind, message, percent) events since last call."""
        events = []
        while True:
            try:
                events.append(self.events.get_nowait())
            except queue.Empty:
                return events

    def request_cancel(self):
        self.cancel.set()


def _display_version(snapshot):
    if snapshot.nacp:
        text = snapshot.nacp.read_bytes()[0x3060:0x3070].split(b"\0")[0].decode("utf-8", "replace")
        if text:
            return text
    return f"dump-{snapshot.version}"


def _game_snapshot(folder, index):
    snapshots, _ = _require(engine, 'Game packaging').find_snapshots(folder)
    if not 0 <= index < len(snapshots):
        raise ValueError("Snapshot no longer exists. Scan the folder again.")
    return snapshots[index]


def scan_game(folder, cancel=None, notify=None):
    found, skipped = _require(engine, 'Game packaging').find_snapshots(folder)
    return {
        "snapshots": [
            {
                "index": i,
                "root": str(s.root),
                "title": s.title,
                "title_id": f"{s.title_id:016X}",
                "version": s.version,
                "label": s.label,
                "display_version": _display_version(s),
            }
            for i, s in enumerate(found)
        ],
        "skipped": [str(p) for p in skipped],
    }


def build_game(folder, index, output, title, display_version, artwork=None,
               verify=True, package_folder=False, cancel=None, notify=None):
    snapshot = _game_snapshot(folder, index)
    return _require(engine, 'Game packaging').build(
        snapshot,
        output,
        title or snapshot.title,
        display_version or _display_version(snapshot),
        artwork_path=str(artwork) if artwork else None,
        verify=bool(verify),
        package_folder=bool(package_folder),
        notify=notify,
        cancel=cancel,
    )


def scan_dlc(folder, title_id="", cancel=None, notify=None):
    found = _require(dlc, 'DLC packaging').find_snapshots(folder, title_id or None)
    return {
        "snapshots": [
            {
                "index": i,
                "root": str(s.root),
                "title_id": f"{s.title_id:016X}",
                "base_id": f"{s.base_id:016X}",
                "version": s.version,
                "label": s.label,
            }
            for i, s in enumerate(found)
        ]
    }


def build_dlc(folder, index, output, base_game="", verify=True, cancel=None, notify=None):
    dlc = _require(dlc, 'DLC packaging')
    found = dlc.find_snapshots(folder)
    if not 0 <= index < len(found):
        raise ValueError("DLC snapshot no longer exists. Scan the folder again.")
    return dlc.build(
        found[index],
        output,
        verify_output=bool(verify),
        base_game=str(base_game) if base_game else None,
        notify=notify,
        cancel=cancel,
    )


def pack_nup(folder, output, title="", latest=True, artwork=None, cancel=None, notify=None):
    tools = _require(tools, 'NUP packaging')
    return tools.pack_folder(
        folder,
        output,
        latest_snapshot=bool(latest),
        title=title or "",
        artwork=str(artwork) if artwork else None,
        cancel=cancel,
        notify=notify,
    )


def nsp_to_nup(source, output, cancel=None, notify=None):
    return _require(tools, 'NSP to NUP').nsp_to_nup(source, output, cancel=cancel, notify=notify)


def nup_to_nsp(source, output, cancel=None, notify=None):
    return _require(tools, 'NUP to NSP').nup_to_nsp(source, output, cancel=cancel, notify=notify)


def inspect_nup(source, verify=False, cancel=None, notify=None):
    return _require(tools, 'NUP inspection').inspect(source, verify=bool(verify), notify=notify, cancel=cancel)


def extract_nsp(source, output, prod_keys="", title_keys="", update="", mode="Folder",
                cancel=None, notify=None):
    nsp_extract = _require(nsp_extract, 'NSP extraction')
    update_path = str(update) if update else None
    if mode == "NUP":
        return nsp_extract.nsp_to_nup(
            source,
            output,
            update=update_path,
            prod_keys=str(prod_keys) if prod_keys else None,
            title_keys=str(title_keys) if title_keys else None,
            notify=notify,
            cancel=cancel,
        )
    return nsp_extract.extract(
        source,
        output,
        update=update_path,
        prod_keys=str(prod_keys) if prod_keys else None,
        title_keys=str(title_keys) if title_keys else None,
        notify=notify,
        cancel=cancel,
    )
