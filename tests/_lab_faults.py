"""Probe only, never merged: put back one old defect of the install lab, to see its test go red by assertion.

``python tests/_lab_faults.py checkout <id>`` changes the wrapper in the checkout, before the wheel is built. ``apply(python)`` changes the core
installed in a venv. A text that is not there is an error: a fault that was not put back proves nothing."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

WRAPPER = {
    "221": [("_pin.py", 'lower() == "uv":', 'lower() == "never":')],
    "331": [("_version.py", "return declared + EDITABLE, record", "return record, record")],
    "376": [("_pin.py", "    _enforce_core_pin(dist_name, core_preimported=_CORE_PREIMPORTED, stream=stream)", "    return")],
}

CORE = {
    "140": [("_geoip_db.py", "    if _CHECKED_THIS_PROCESS:\n        return False\n    return _state_is_due()", "    return True"),
            ("_geoip_db.py", "    return _asset.state_is_due(_geoip_root(), GEOIP_CHECK_INTERVAL_S)", "    return True")],
    "182": [("download.py", 'return [a["url"], direct]', "return [direct]")],
    "324": [("download.py", "_download_file(sources, archive_path, progress=progress)", "_download_file(sources, archive_path, progress=progress, attempts=1)")],
    "349": [("download.py", "def sweep_orphaned_tmp(root: Path | None = None) -> list:\n", "def sweep_orphaned_tmp(root: Path | None = None) -> list:\n    return []\n")],
    "373": [("download.py", '    raw = getattr(r, "raw", None)\n    read = getattr(raw, "read1", None)\n',
             '    yield from r.iter_content(chunk_size)\n    return\n    raw = getattr(r, "raw", None)\n    read = getattr(raw, "read1", None)\n')],
    "232": [("_geoip_db.py", "    return _asset.machine_lock(_geoip_root(), _LOCK_WAIT_S)", "    import contextlib\n    return contextlib.nullcontext()")],
    "323": [("_geoip_db.py", "attempts = 1 if cached else DOWNLOAD_ATTEMPTS", "attempts = DOWNLOAD_ATTEMPTS")],
    "479": [("_geo.py", "country = ip_to_country(ip, _geoip_database(ip, _proxy_is_set(proxy)))", 'country = "US"')],
    "221": [("installer.py", 'return UV if (record or "").strip().lower() == UV else "pip"', 'return "pip"')],
    "375": [("seal.py", 'python -m invisible_core doctor --fix",', 'python -m invisible_core doctor --repair",')],
    "466": [("_security_state.py", 'version.glob(name + "*") if (g.name == name or g.name.startswith(name + ".")) and _generated_ok(g))',
             'version.glob(GENERATED_PREFIX + "*") if _generated_ok(g))'),
            ("_security_state.py", '    """True when the moment `updated_utc` is more than', '    return False\n    """True when the moment `updated_utc` is more than')],
}


def _change(package: Path, changes: list) -> None:
    for name, old, new in changes:
        path = package / name
        text = path.read_text(encoding="utf-8")
        assert old in text, f"{name}: not there: {old!r}"
        path.write_text(text.replace(old, new), encoding="utf-8")
        for stale in path.parent.glob("__pycache__/" + path.stem + ".*.pyc"):    # a same-length edit within a second keeps a pyc valid
            stale.unlink()


def apply(python: str) -> None:
    changes = CORE.get(os.environ.get("INVPW_LAB_FAULT", ""))
    if not changes:
        return
    purelib = subprocess.run([python, "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"], check=True, capture_output=True,
                             text=True, timeout=120).stdout.strip()
    _change(Path(purelib) / "invisible_core", changes)


if __name__ == "__main__":
    assert sys.argv[1] == "checkout"
    _change(Path(__file__).resolve().parents[1] / "src" / "invisible_playwright", WRAPPER.get(sys.argv[2], []))
