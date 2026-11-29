"""Android storage helpers for the Kivy front-end.

Android file pickers return content:// document URIs while the extraction core
works with filesystem paths. We open the URI via ContentResolver and keep the
file descriptor alive, then hand the core a ``/proc/self/fd/<n>`` path (or its
real underlying path when that is accessible). No file is ever copied.

Every failure is logged to logcat (prefix NSPBOX) and stored in ``last_error``
so the UI can show what happened instead of silently returning an empty field.
"""
from pathlib import Path
import os
import sys

ANDROID = sys.platform == "android"
last_error = ""

# Keep ParcelFileDescriptor objects alive so /proc/self/fd paths stay valid.
_KEEP_OPEN = []


def _log(message):
    print("NSPBOX storage:", message, flush=True)


def _android():
    try:
        import android  # python-for-android bootstrap module
        return android
    except ImportError:
        return None


def app_dir() -> Path:
    """Private, always-writable directory used as a last-resort output path."""
    module = _android()
    if module is not None:
        try:
            return Path(module.storage.app_storage_path())
        except Exception:
            pass
    return Path.home() / ".nsp-box-android"


def shared_dir() -> Path | None:
    """A public Documents folder that survives app uninstalls, when available."""
    if not ANDROID:
        return None
    for candidate in ("/storage/emulated/0/Documents/NSP-Box", "/sdcard/Documents/NSP-Box"):
        path = Path(candidate)
        try:
            path.mkdir(parents=True, exist_ok=True)
            if os.access(path, os.W_OK):
                return path
        except OSError:
            continue
    return None


def default_output_dir() -> Path:
    return shared_dir() or app_dir()


def _parsed_uri(uri):
    from jnius import autoclass

    return autoclass("android.net.Uri").parse(uri)


def resolve_uri(uri: str) -> str | None:
    """Resolve a SAF content:// URI without copying the file."""
    global last_error
    _log(f"resolve URI: {uri}")

    # Keep the descriptor alive for the whole session. The core can then use
    # /proc/self/fd/<n>, which needs no duplicate of the NSP on disk.
    try:
        from jnius import autoclass

        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        parsed = _parsed_uri(uri)
        descriptor = PythonActivity.mActivity.getContentResolver().openFileDescriptor(parsed, "r")
        if descriptor is not None:
            fd = descriptor.getFd()
            _KEEP_OPEN.append(descriptor)
            proc_path = f"/proc/self/fd/{fd}"
            real = os.path.realpath(proc_path)
            _log(f"fd {fd} real path: {real}")
            if real.startswith(("/storage/", "/mnt/")) and os.access(real, os.R_OK):
                return real
            if os.path.exists(proc_path):
                return proc_path
    except Exception as exc:
        _log(f"fd lookup failed: {exc}")

    # externalstorage document IDs sometimes encode the real path directly.
    try:
        document_id = _parsed_uri(uri).getLastPathSegment() or ""
    except Exception:
        document_id = ""
    if ":" in document_id:
        root, relative = document_id.split(":", 1)
        if root.startswith(("raw", "home")):
            return "/storage/emulated/0/" + relative
        if root.startswith("documents"):
            return "/storage/emulated/0/Documents/" + relative

    last_error = "picked URI cannot be opened; type the NSP path manually"
    _log(last_error)
    return None


def normalize(value: object) -> str:
    """Turn a typed path or picker result into a filesystem path string."""
    global last_error
    text = str(value or "").strip().strip('"')
    if not text:
        last_error = "empty picker result"
        return ""
    if text.startswith("content://"):
        resolved = resolve_uri(text)
        if resolved:
            last_error = ""
            return resolved
        return ""
    if text.startswith("file://"):
        return text[len("file://"):]
    last_error = ""
    return os.path.expanduser(text)


def pick_folder(title: str = "Choose folder") -> str:
    """Open the Android document picker. Returns '' when unsupported/cancelled."""
    global last_error
    if not ANDROID:
        last_error = "folder picker is Android-only"
        return ""
    try:
        from plyer import filechooser

        chosen = filechooser.open_dir(title=title)
        if not chosen:
            last_error = "folder picker cancelled"
            return ""
        return normalize(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)
    except Exception as exc:
        last_error = f"folder picker failed: {exc}"
        _log(last_error)
        return ""


def pick_file(title: str = "Choose file") -> str:
    global last_error
    if not ANDROID:
        last_error = "file picker is Android-only"
        return ""
    try:
        from plyer import filechooser

        chosen = filechooser.open_file(title=title)
        if not chosen:
            last_error = "file picker cancelled"
            return ""
        result = chosen[0] if isinstance(chosen, (list, tuple)) else chosen
        _log(f"picker returned: {result!r}")
        return normalize(result)
    except Exception as exc:
        last_error = f"file picker failed: {exc}"
        _log(last_error)
        return ""


def output_path(directory: str, filename: str, suffix: str = ".nsp") -> str:
    """Build an output path with a forced extension."""
    name = Path(filename).name or "Game" + suffix
    if not name.lower().endswith(suffix.lower()):
        name += suffix
    return str(Path(normalize(directory) or str(default_output_dir())) / name)
