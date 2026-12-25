"""Temporary (branch probe/79-key-own, never merged): the files of part 3 with the held-key test repeated among them.

Arm a: each copy is the test as it is. Arm b: the same file launched headed, with a line a popup round saying whether the popup
already had the focus when its listeners were attached and whether it said it."""
import pathlib
import re
import sys

NAME = "tests/test_a_key_let_go_reaches_what_was_in_front_at_that_instant_e2e.py"
args_file, arm = pathlib.Path(sys.argv[1]), sys.argv[2]
copies_wanted = {"a": 40, "b": 30}[arm]
files = [a for a in args_file.read_text(encoding="utf-8").split() if a != NAME]
source = pathlib.Path(NAME).read_text(encoding="utf-8")

SAY = '''def _kf_had(page, copy, case):
    import os
    page.wait_for_timeout(300)
    keys = page.evaluate("window.__keys")
    had = any(k[:2] == ["popup", "had focus"] for k in keys)
    heard = any(k[:2] == ["popup", "focus"] for k in keys)
    folder = os.path.join(os.environ["RUNNER_TEMP"], "invpw-evidence", "focus")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "had-%02d.txt" % copy), "a", encoding="utf-8") as fh:
        fh.write("had=%d heard=%d back=%d up=%s case=%s\\n" % (had, heard, _took_the_front_back(keys) is not None,
                 ",".join(k[0] for k in keys if k[1] == "keyup"), case))


def test_a_key_let_go_reaches_what_was_in_front_at_that_instant('''


def replaced(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


copies = []
for n in range(copies_wanted):
    copy = "tests/test_a_key_let_go_hunt_%02d_e2e.py" % n
    text = replaced(source, 'focus_evidence("let_go")', 'focus_evidence("let_go%02d")' % n)
    if arm == "b":
        text = replaced(text, "headless=True) as browser:", "headless=False) as browser:")
        text = replaced(text, "def test_a_key_let_go_reaches_what_was_in_front_at_that_instant(", SAY)
        text, calls = re.subn(r"(?m)^( +)close_popup\(case\)$", r"\1_kf_had(page, %d, case)\n\1close_popup(case)" % n, text)
        assert calls == 2, calls
    compile(text, copy, "exec")
    pathlib.Path(copy).write_text(text, encoding="utf-8")
    copies.append(copy)
spread = [((i + 0.5) / len(files), f) for i, f in enumerate(files)] + [((n + 0.5) / copies_wanted, f) for n, f in enumerate(copies)]
args_file.write_text("".join(f + "\n" for _, f in sorted(spread)), encoding="utf-8", newline="\n")
print("arm %s: %d other files, %d copies" % (arm, len(files), len(copies)))
