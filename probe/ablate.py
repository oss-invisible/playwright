"""TEMPORARY probe, never merged: copies of the product's engine with one piece of Juggler taken out of omni.ja, on the runner only.

Arms: abl-repack (omni.ja rewritten, nothing taken out: what the rewriting itself costs), abl-a (no agents and no worlds for an initial
about:blank that is still uncommitted: they are built at the document that replaces it, or 1 s later if the window stays on it), abl-b
(updateViewportSize returns at once for a window that was already sized to that viewport), abl-c (nothing about a page that a page
opened is told to the client), abl-ab, abl-abc. Every patched copy also leaves window.dump on, so that each piece can say once that it ran.
"""
import os
import shutil
import struct
import subprocess
import sys
import zipfile
import zlib

SAY_SO = {"juggler/components/Juggler.js": [(
    '          else Services.prefs.clearUserPref("browser.dom.window.dump.enabled");\n        }\n',
    '          else Services.prefs.clearUserPref("browser.dom.window.dump.enabled");\n        }\n'
    '        Services.prefs.setBoolPref("browser.dom.window.dump.enabled", true);\n')]}

A = {"juggler/content/JugglerFrameChild.sys.mjs": [
    ("export class JugglerFrameChild extends JSWindowActorChild {\n",
     "let ablateSaid = false;\nconst ablateSkipped = new Set();\n\nexport class JugglerFrameChild extends JSWindowActorChild {\n"),
    ("""    if (!agents) {
      agents = initialize(this.browsingContext, this.docShell);
      topBrowingContextToAgents.set(this.browsingContext, agents);
    }
    agents.channel.bindToActor(this);
    agents.actor = this;
  }
""", """    const build = () => {
      const built = initialize(this.browsingContext, this.docShell);
      topBrowingContextToAgents.set(this.browsingContext, built);
      built.channel.bindToActor(this);
      built.actor = this;
      if (ablateSkipped.delete(this.browsingContext.id))
        built.frameTree.forcePageReady();
    };
    if (!agents) {
      if (this.document.isUncommittedInitialDocument) {
        if (!ablateSaid) {
          ablateSaid = true;
          dump('ABLATE a skipped an initial blank\\n');
        }
        ablateSkipped.add(this.browsingContext.id);
        this._ablateTimer = Cc['@mozilla.org/timer;1'].createInstance(Ci.nsITimer);
        this._ablateTimer.initWithCallback(() => {
          try {
            if (!topBrowingContextToAgents.get(this.browsingContext) && this.document)
              build();
          } catch (e) {
            // the actor of a document that is gone
          }
        }, 1000, Ci.nsITimer.TYPE_ONE_SHOT);
        return;
      }
      build();
      return;
    }
    agents.channel.bindToActor(this);
    agents.actor = this;
  }
""")]}

B = {"juggler/TargetRegistry.js": [
    ("""    if (viewportSize) {
      const {width, height} = viewportSize;
      this._linkedBrowser.style.setProperty('width', width + 'px');
""", """    if (viewportSize) {
      const {width, height} = viewportSize;
      if (this._window.__ablateSized === width + 'x' + height) {
        if (!this._window.__ablateSaid) {
          this._window.__ablateSaid = true;
          dump('ABLATE b left a sized window alone\\n');
        }
        return;
      }
      this._linkedBrowser.style.setProperty('width', width + 'px');
"""),
    ("""        this._moveOntoDeclaredOrigin();
    } else {
      this._releaseViewport();
""", """        this._moveOntoDeclaredOrigin();
      this._window.__ablateSized = width + 'x' + height;
    } else {
      this._releaseViewport();
""")]}

C = {"juggler/protocol/Dispatcher.js": [(
    "  _emitEvent(sessionId, eventName, params) {\n",
    """  _emitEvent(sessionId, eventName, params) {
    this._ablate ||= {muted: new Set(), said: false};
    if (eventName === 'Browser.attachedToTarget' && params.targetInfo.openerId)
      this._ablate.muted.add(params.sessionId);
    if (this._ablate.muted.has(sessionId) || this._ablate.muted.has(params?.sessionId)) {
      if (!this._ablate.said) {
        this._ablate.said = true;
        dump('ABLATE c kept an opened page from the client\\n');
      }
      return;
    }
""")]}


def together(*parts):
    out = {}
    for part in parts:
        for name, changes in part.items():
            out.setdefault(name, []).extend(changes)
    return out


PATCHES = {"abl-repack": {}, "abl-a": A, "abl-b": B, "abl-c": C, "abl-ab": together(A, B), "abl-abc": together(A, B, C)}


def entries(path):
    """(name, bytes) of omni.ja: Mozilla puts the central directory at offset 4, which zipfile does not read."""
    with open(path, "rb") as fh:
        blob = fh.read()
    if blob[4:8] != b"PK\x01\x02":
        with zipfile.ZipFile(path) as z:
            return [(i.filename, z.read(i.filename)) for i in z.infolist()]
    out, pos = [], 4
    while blob[pos:pos + 4] == b"PK\x01\x02":
        method, csize = struct.unpack_from("<H", blob, pos + 10)[0], struct.unpack_from("<I", blob, pos + 20)[0]
        n, extra, comment = struct.unpack_from("<HHH", blob, pos + 28)
        local = struct.unpack_from("<I", blob, pos + 42)[0]
        name = blob[pos + 46:pos + 46 + n].decode("utf-8")
        ln, lx = struct.unpack_from("<HH", blob, local + 26)
        data = blob[local + 30 + ln + lx:local + 30 + ln + lx + csize]
        out.append((name, zlib.decompress(data, -15) if method == 8 else data))
        pos += 46 + n + extra + comment
    return out


def patch(engine_dir, arm):
    """Apply the changes of one arm to every omni.ja that holds Juggler; fail if an anchor is not there."""
    wanted = together(SAY_SO, PATCHES[arm])
    done = set()
    for omni in [os.path.join(engine_dir, "omni.ja"), os.path.join(engine_dir, "browser", "omni.ja")]:
        if not os.path.exists(omni):
            continue
        found = entries(omni)
        if not any("juggler" in name for name, _ in found):
            continue
        cached = 0
        with zipfile.ZipFile(omni + ".new", "w", zipfile.ZIP_STORED) as new:
            for name, data in found:
                if name.startswith("jsloader/") and "juggler" in name:
                    cached += 1
                    continue
                for suffix, changes in wanted.items():
                    if name.endswith(suffix):
                        text = data.decode("utf-8").replace("\r\n", "\n")
                        for before, after in changes:
                            assert text.count(before) == 1, (arm, name, before, text.count(before))
                            text = text.replace(before, after)
                        data = text.encode("utf-8")
                        done.add(suffix)
                new.writestr(name, data)
        os.replace(omni + ".new", omni)
        print("arm %s: rewrote %s (%d precompiled Juggler scripts dropped)" % (arm, omni, cached), flush=True)
    if done != set(wanted):
        names = [n for o in (os.path.join(engine_dir, "omni.ja"), os.path.join(engine_dir, "browser", "omni.ja")) if os.path.exists(o)
                 for n, _ in entries(o) if "juggler" in n.lower()]
        raise SystemExit("FAIL arm %s: replaced %s of %s; Juggler entries: %s" % (arm, sorted(done), sorted(wanted), names))


def engine(executable, arm, root):
    """A sealed copy of the engine for one arm: (executable, seal file)."""
    copy = os.path.join(root, "engine-" + arm)
    shutil.copytree(os.path.dirname(executable), copy, symlinks=True)
    patch(copy, arm)
    path = os.path.join(copy, os.path.basename(executable))
    seal = os.path.join(root, "seal-%s.json" % arm)
    subprocess.run([sys.executable, "-m", "invisible_core", "seal", "--binary", path, "--tag", os.environ["SEAL_TAG"], "-o", seal], check=True)
    return path, seal
