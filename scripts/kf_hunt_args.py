"""Temporary (branch probe/79-key-hunt, never merged): the files of part 3 with the held-key test repeated among them.

Arm a: each copy launches ``headless=True``, so each session has a desktop of its own and no other program can be in front of it.
Arm b: headed as the test is, with the engine's trace and a debugger on the parent (tests/_kf_watch.py)."""
import pathlib
import sys

NAME = "tests/test_a_key_let_go_reaches_what_was_in_front_at_that_instant_e2e.py"
args_file, arm = pathlib.Path(sys.argv[1]), sys.argv[2]
copies_wanted = {"a": 40, "b": 15}[arm]
files = [a for a in args_file.read_text(encoding="utf-8").split() if a != NAME]
source = pathlib.Path(NAME).read_text(encoding="utf-8")


def replaced(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


LAUNCH = "InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False) as browser:"
copies = []
for n in range(copies_wanted):
    copy = "tests/test_a_key_let_go_hunt_%02d_e2e.py" % n
    text = replaced(source, 'focus_evidence("let_go")', 'focus_evidence("let_go%02d")' % n)
    end = '    assert not wrong, "\\n".join(wrong)'
    text = replaced(text, "    wrong = []\n", "    wrong = []\n    import _kf_watch\n")
    text = replaced(text, end, '    _kf_watch.note("%s", %d, wrong)\n%s' % (arm, n, end))
    if arm == "a":
        text = replaced(text, LAUNCH, "InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, headless=True) as browser:")
    else:
        text = replaced(text, "with focus_evidence(", "with _kf_watch.watch(%d, wrong) as watching, focus_evidence(" % n)
        text = replaced(text, "        page.goto(site)\n", "        page.goto(site)\n        watching.attach()\n")
    pathlib.Path(copy).write_text(text, encoding="utf-8")
    copies.append(copy)
spread = [((i + 0.5) / len(files), f) for i, f in enumerate(files)] + [((n + 0.5) / copies_wanted, f) for n, f in enumerate(copies)]
args_file.write_text("".join(f + "\n" for _, f in sorted(spread)), encoding="utf-8", newline="\n")
print("arm %s: %d other files, %d copies" % (arm, len(files), len(copies)))
