"""Copy the extraction core into the Chaquopy Python source directory."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
OUT = HERE / "app/src/main/python"

MODULES = ("nsp_extract.py", "nup_format.py", "container_format.py")
FORBIDDEN = ("tkinter", "PySide6", "ImageTk", "native_dialog", "emulator_patch")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for name in MODULES:
        text = (SRC / name).read_text(encoding="utf-8")
        hits = [token for token in FORBIDDEN if token in text]
        if hits:
            print(f"ERROR: {name} has UI-only imports: {hits}", file=sys.stderr)
            return 1
        (OUT / name).write_text(text, encoding="utf-8")

    # nsp_extract only needs metadata_for from nup_tools.
    tools = (SRC / "nup_tools.py").read_text(encoding="utf-8")
    start = tools.index("def metadata_for(")
    end = tools.index("\ndef ", start + 1)
    shim = ('"""Minimal nup_tools shim for the extraction-only app."""\n\n'
            + tools[start:end].rstrip() + "\n")
    (OUT / "nup_tools.py").write_text(shim, encoding="utf-8")
    print(f"Prepared {len(MODULES)} core modules + nup_tools shim in {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
