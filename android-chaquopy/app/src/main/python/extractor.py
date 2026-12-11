"""Bridge from the Kotlin UI to the shared nsp_extract core."""
import os
import tempfile
import traceback
from pathlib import Path

def _pick_tempdir():
    """Find a directory where Python can really create temp files."""
    home = os.environ.get("HOME") or ""
    candidates = [
        home,
        os.path.join(home, "cache") if home else "",
        "/data/user/0/com.nspbox.plus/cache",
        "/data/user/0/com.nspbox.plus/files",
        "/storage/emulated/0/Android/data/com.nspbox.plus/files",
    ]
    for path in candidates:
        if not path or not os.path.isdir(path):
            continue
        try:
            probe = tempfile.NamedTemporaryFile(dir=path, prefix="nspbox-", delete=True)
            probe.close()
            print("NSPBOX tempdir:", path, flush=True)
            return path
        except Exception as exc:
            print("NSPBOX tempdir rejected", path, exc, flush=True)
    print("NSPBOX tempdir fallback: None", flush=True)
    return None


tempfile.tempdir = _pick_tempdir()


def run_dlc(files, prod="", title="", output_dir="", filename="", mode="Folder"):
    """Convert retail add-on (.nsp) files to a dump folder, one .nup, or plaintext .nsp files."""
    import nsp_extract

    def optional(value):
        value = (value or "").strip()
        return value or None

    def base_name(path):
        return os.path.basename(str(path))

    chosen = [str(f).strip() for f in (files or []) if str(f).strip()]
    if not chosen:
        return "Choose at least one retail DLC NSP first"
    for label, value in (("Prod keys", prod), ("Title keys", title)):
        value = (value or "").strip()
        if value and not os.path.exists(value):
            return "{} not found: {}".format(label, value)

    out_dir = (output_dir or "").strip()
    if not out_dir:
        out_dir = os.path.dirname(chosen[0]) if os.path.exists(chosen[0]) else (os.environ.get("HOME") or ".")
    Path(out_dir).mkdir(parents=True, exist_ok=True)

    lines, addons = [], []
    for path in chosen:
        if not os.path.exists(path):
            lines.append("FAILED {}: not found".format(base_name(path)))
            continue
        try:
            info = nsp_extract.probe_container(
                path, prod_keys=optional(prod), title_keys=optional(title))
        except Exception as exc:
            lines.append("FAILED {}: {}".format(base_name(path), exc))
            continue
        if info["kind"] != "addon":
            lines.append("SKIPPED {}: not an add-on package ({})".format(base_name(path), info["kind"]))
            continue
        addons.append(path)
    if not addons:
        lines.append("No retail DLC NSP could be converted.")
        return "\n".join(lines)

    try:
        if mode == "NSP":
            for path in addons:
                try:
                    r = nsp_extract.nsp_to_nsp_dlc(
                        path, out_dir,
                        prod_keys=optional(prod), title_keys=optional(title), notify=_notify)
                    lines.append("DLC {} v{} -> {}".format(
                        r["title_id"], r["version"], base_name(r["output"])))
                except Exception as exc:
                    lines.append("FAILED {}: {}".format(base_name(path), exc))
        elif mode == "NUP":
            name = (filename or "").strip() or Path(addons[0]).stem
            if not name.lower().endswith(".nup"):
                name += ".nup"
            output = Path(out_dir) / name
            stem, suffix, n = output.stem, output.suffix, 2
            while output.exists():
                output = output.with_name("{}-{}{}".format(stem, n, suffix))
                n += 1
            result = nsp_extract.nsp_to_nup_dlc(
                addons, str(output),
                prod_keys=optional(prod), title_keys=optional(title), notify=_notify)
            for d in result["dlcs"]:
                lines.append("DLC {} v{}: {} files -> {}".format(
                    d["title_id"], d["version"], d["files"], output.name))
        else:
            name = (filename or "").strip() or "ExtractedDLC"
            output = Path(out_dir) / name
            result = nsp_extract.extract_dlc(
                addons, str(output),
                prod_keys=optional(prod), title_keys=optional(title), notify=_notify)
            for d in result["dlcs"]:
                lines.append("DLC {} v{}: {} files -> {}".format(
                    d["title_id"], d["version"], d["files"], output))
    except Exception as exc:
        full = traceback.format_exc()
        print("NSPBOX DLC EXCEPTION\n" + full, flush=True)
        lines.append("Error: {}: {}".format(type(exc).__name__, exc))
    return "\n".join(lines)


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
        elif mode == "NSP":
            if not name.lower().endswith(".nsp"):
                name += ".nsp"
            output = str(Path(out_dir) / name)
            nsp_extract.nsp_to_nsp(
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
        full = traceback.format_exc()
        print("NSPBOX EXCEPTION\n" + full, flush=True)
        detail = full.strip().splitlines()
        return "Error: {}: {}\n{}".format(type(exc).__name__, exc, detail[-2] if len(detail) > 1 else "")
