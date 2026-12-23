"""Probe: put the activation wait of the source branch into the omni.ja of an extracted candidate."""
import glob
import sys
import zipfile

OLD = """        lastPageActivatedByClient = this;
        this._window.focus();
      }
"""
NEW = """        lastPageActivatedByClient = this;
        const activeWindow = Services.focus.activeWindow;
        const activated = activeWindow && activeWindow !== this._window
            ? Promise.race([helper.awaitEvent(this._window, 'activate'), helper.awaitEvent(this._window, 'unload')])
            : null;
        this._window.focus();
        await activated;
      }
"""

done = 0
for jar in glob.glob(sys.argv[1] + "/**/omni.ja", recursive=True):
    with zipfile.ZipFile(jar) as src:
        entries = [(i.filename, src.read(i)) for i in src.infolist()]
    if not any(n.endswith("TargetRegistry.js") for n, _ in entries):
        continue
    with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as out:
        for name, data in entries:
            if name.endswith("TargetRegistry.js"):
                text = data.decode()
                assert text.count(OLD) == 1, "the source text is not in " + name
                data = text.replace(OLD, NEW).encode()
                done += 1
                print("patched", jar, name)
            out.writestr(name, data)
assert done == 1, done
