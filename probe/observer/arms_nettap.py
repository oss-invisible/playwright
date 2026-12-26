"""Arms of the C++ network events probe (branch e80/nettap-probe only).

To use in probe/observer of the bench: copy this file next to arms.py and add, after ARMS in arms.py,
``import arms_nettap; ARMS.update(arms_nettap.build(sys.modules[__name__]))``.
The engine must be the candidate built with juggler/nettap/; every arm below is a repacked copy of it, like the others.

    python arms_nettap.py <directory of arms.py> <engine source checkout>     checks each anchor and parses each patched script

Base of every tap arm: the JavaScript listener, the JavaScript observers and (except tap3p) the proxy filter are off, as in ``off``; PageHandler then starts
the C++ tap for the page. Documents get no network event in these arms, as in ``off``.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PAGE_HANDLER = "juggler/protocol/PageHandler.js"
ANCHOR = "    this._pageNetwork = PageNetwork.forPageTarget(target);\n"

# level: 0 observe, listen, callbacks and redirect with no record; 1 records built and dropped; 2 JSON written on the writer thread and dropped;
# 3 written to the pipe. bodies: the response body is also copied to a file.
def _start(level, bodies=False):
    directory = "PathUtils.join(PathUtils.tempDir, 'juggler-nettap')" if bodies else "''"
    return [(ANCHOR, ANCHOR +
             "    {\n"
             "      const tap = Cc['@mozilla.org/juggler/nettap;1'].getService(Ci.nsIJugglerNetTap);\n"
             "      const names = [];\n"
             "      for (const key in Ci.nsIContentPolicy) {\n"
             "        const value = Ci.nsIContentPolicy[key];\n"
             "        if (typeof value === 'number' && value >= 0 && names[value] === undefined)\n"
             "          names[value] = key;\n"
             "      }\n"
             "      tap.start(%d, Array.from(names, name => name || 'TYPE_OTHER'));\n"
             "      tap.attachSession(target._browserId, session.sessionId(), %s);\n"
             "    }\n" % (level, directory))]


def build(arms):
    """The arms, from the module arms.py of the bench (given, so that this file does not depend on where it lies)."""
    of, observer = arms.of, arms.OBSERVER
    no_filter_kept = of(observer, arms.NO_LISTENER[:1] + arms.NO_OBSERVERS)
    out = {"tap%d" % level: arms.OFF + of(PAGE_HANDLER, _start(level)) for level in (0, 1, 2, 3)}
    out["tap3p"] = no_filter_kept + of(PAGE_HANDLER, _start(3))             # the JavaScript proxy filter stays on
    out["tap3c"] = arms.OFF + of(PAGE_HANDLER, _start(3, bodies=True))       # the body goes to a file
    out["offp"] = no_filter_kept                                             # off with the proxy filter: what the filter alone costs
    return out


def main():
    bench, source = Path(sys.argv[1]), Path(sys.argv[2])
    sys.path.insert(0, str(bench))
    import arms
    out = build(arms)
    with tempfile.TemporaryDirectory() as work:
        for arm, replacements in out.items():
            for target in sorted({t for t, _, _ in replacements}):
                data = (source / target).read_bytes()
                patched = arms.patched(data, arm, [(o, n) for t, o, n in replacements if t == target])
                path = Path(work) / ("%s-%s.mjs" % (arm, Path(target).stem))
                path.write_bytes(patched)
                if b"\nexport " not in patched and b"\nimport " not in patched:
                    path = path.rename(path.with_suffix(".cjs"))
                subprocess.run([shutil.which("node"), "--check", str(path)], check=True)
            print(arm, "ok", len(replacements), "replacements")


if __name__ == "__main__":
    main()
