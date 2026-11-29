"""Android storage helpers for the Kivy front-end.

Android file pickers return content:// document URIs, while the packaging core
works with real filesystem paths. On API >= 29 the picker may hand back a URI
that cannot be mapped to a path. We resolve the common external-storage cases
on a best-effort basis; if that fails the user can type a shared-storage path
directly (for example /storage/emulated/0/Download/MyGame).
"""
from pathlib import Path
import os
import sys

ANDROID = sys.platform == "android"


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


def resolve_uri(uri: str) -> str | None:
    """Best-effort content:// -> real path for the externalstorage provider."""
    try:
        from jnius import autoclass

        parsed = autoclass("android.net.Uri").parse(uri)
        document_id = parsed.getLastPathSegment() or ""
    except Exception:
        return None
    if ":" not in document_id:
        return None
    root, relative = document_id.split(":", 1)
    if root.startswith("raw") or root.startswith("home"):
        return "/storage/emulated/0/" + relative
    if root.startswith("documents"):
        return "/storage/emulated/0/Documents/" + relative
    return None


def normalize(value: object) -> str:
    """Turn a typed path or picker result into a filesystem path string."""
    text = str(value or "").strip().strip('"')
    if not text:
        return ""
    if text.startswith("content://"):
        resolved = resolve_uri(text)
        return resolved or ""
    if text.startswith("file://"):
        return text[len("file://"):]
    return os.path.expanduser(text)


def pick_folder(title: str = "Choose folder") -> str:
    """Open the Android document picker. Returns '' when unsupported/cancelled."""
    if not ANDROID:
        return ""
    try:
        from plyer import filechooser

        chosen = filechooser.open_dir(title=title)
        if not chosen:
            return ""
        return normalize(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)
    except Exception:
        return ""


def pick_file(title: str = "Choose file") -> str:
    if not ANDROID:
        return ""
    try:
        from plyer import filechooser

        chosen = filechooser.open_file(title=title)
        if not chosen:
            return ""
        return normalize(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)
    except Exception:
        return ""


def output_path(directory: str, filename: str, suffix: str = ".nsp") -> str:
    """Build a non-overwriting-style output path with a forced extension."""
    name = Path(filename).name or "Game" + suffix
    if not name.lower().endswith(suffix.lower()):
        name += suffix
    return str(Path(normalize(directory) or str(default_output_dir())) / name)
