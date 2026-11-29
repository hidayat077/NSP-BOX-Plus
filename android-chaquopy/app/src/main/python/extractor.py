"""Bridge from the Kotlin UI to the shared nsp_extract core."""
import os
import tempfile
import traceback
from pathlib import Path

# Chaquopy's default tempdir may not exist; use the app-private HOME.
if os.environ.get("HOME") and os.path.isdir(os.environ["HOME"]):
    tempfile.tempdir = os.environ["HOME"]


def register_fd(fd, label=None):
    """Return a path Python can open for a descriptor held by Kotlin."""
    return "/proc/self/fd/{}".format(int(fd))


def _notify(message, percent=None):
    try:
        from java import jclass

        jclass("com.nspbox.plus.MainActivity").updateProgress(str(message), int(percent or 0))
    except Exception:
        pass


def run(base, update="", prod="", title="", output_dir="", filename="", mode="Folder"):
    import nsp_extract

    base = (base or "").strip()
    if not base:
        return "Choose a base NSP first"

    for label, value in (("Base NSP", base), ("Update NSP", update),
                         ("Prod keys", prod), ("Title keys", title)):
        value = (value or "").strip()
        if value and not os.path.exists(value):
            return "{} not found: {}".format(label, value)

    def optional(value):
        value = (value or "").strip()
        return value or None

    out_dir = (output_dir or "").strip()
    if not out_dir:
        out_dir = os.path.dirname(base) if os.path.exists(base) else (os.environ.get("HOME") or ".")
    name = (filename or "").strip() or "ExtractedGame"
    Path(out_dir).mkdir(parents=True, exist_ok=True)

    try:
        if mode == "NUP":
            if not name.lower().endswith(".nup"):
                name += ".nup"
            output = str(Path(out_dir) / name)
            nsp_extract.nsp_to_nup(
                base,
                output,
                update=optional(update),
                prod_keys=optional(prod),
                title_keys=optional(title),
                notify=_notify,
            )
        else:
            output = str(Path(out_dir) / name)
            nsp_extract.extract(
                base,
                output,
                update=optional(update),
                prod_keys=optional(prod),
                title_keys=optional(title),
                notify=_notify,
            )
        return "Done: " + output
    except Exception as exc:
        detail = traceback.format_exc().strip().splitlines()
        return "Error: {}: {}\n{}".format(type(exc).__name__, exc, detail[-2] if len(detail) > 1 else "")
