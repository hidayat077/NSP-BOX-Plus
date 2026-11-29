"""Copy the UI-free Python core into app_core/ before a buildozer build.

The Android app must not import the Tk desktop UI. Only the modules listed
below are copied, and the copy is rejected if any Tk/Qt import sneaks in.
Run this from the android/ folder (build.sh does it automatically).
"""
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
OUT = HERE / "app_core"

# Modules that form the portable packaging/format core. Deliberately excludes:
# app.py, ui.py, ambient.py, native_dialog.py, the *_panel.py files,
# crop_dialog.py, startup_notice.py and emulator_patch.py (Windows PE only).
# This APK is extraction-only. nsp_to_nup() needs nup_format + metadata_for;
# the rest of the packaging modules (and Pillow) are deliberately not shipped.
MODULES = ("nsp_extract.py", "nup_format.py")

FORBIDDEN = ("tkinter", "PySide6", "ImageTk", "native_dialog", "emulator_patch")


def main() -> int:
    if not SRC.is_dir():
        print(f"ERROR: source folder not found: {SRC}", file=sys.stderr)
        return 1
    OUT.mkdir(exist_ok=True)
    for name in MODULES:
        source = SRC / name
        if not source.is_file():
            print(f"ERROR: missing core module: {source}", file=sys.stderr)
            return 1
        text = source.read_text(encoding="utf-8")
        hits = [token for token in FORBIDDEN if token in text]
        if hits:
            print(f"ERROR: {name} contains UI-only references: {hits}", file=sys.stderr)
            return 1
        shutil.copy2(source, OUT / name)

    # nsp_extract.build_nup_packages() imports nup_tools only for metadata_for.
    # Ship a tiny shim with just that function instead of the whole packaging
    # stack (which would pull in engine -> Pillow and verify_format).
    tools = (SRC / "nup_tools.py").read_text(encoding="utf-8")
    start = tools.index("def metadata_for(")
    end = tools.index("\ndef ", start + 1)
    shim = ('"""Minimal nup_tools shim for the extraction-only Android app."""\n\n'
            + tools[start:end].rstrip() + "\n")
    (OUT / "nup_tools.py").write_text(shim, encoding="utf-8")

    print(f"Copied {len(MODULES)} UI-free core modules plus nup_tools shim into {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
