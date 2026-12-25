"""Temporary (branch probe/79-key-hunt, never merged): the files of part 3 with the held-key test repeated among them."""
import pathlib
import sys

COPIES = 30
NAME = "tests/test_a_key_let_go_reaches_what_was_in_front_at_that_instant_e2e.py"
args_file = pathlib.Path(sys.argv[1])
files = [a for a in args_file.read_text(encoding="utf-8").split() if a != NAME]
source = pathlib.Path(NAME).read_text(encoding="utf-8")
assert source.count('focus_evidence("let_go")') == 1
copies = []
for n in range(COPIES):
    copy = "tests/test_a_key_let_go_hunt_%02d_e2e.py" % n
    pathlib.Path(copy).write_text(source.replace('focus_evidence("let_go")', 'focus_evidence("let_go%02d")' % n), encoding="utf-8")
    copies.append(copy)
spread = [((i + 0.5) / len(files), f) for i, f in enumerate(files)] + [((n + 0.5) / COPIES, f) for n, f in enumerate(copies)]
args_file.write_text("".join(f + "\n" for _, f in sorted(spread)), encoding="utf-8", newline="\n")
print("%d other files, %d copies" % (len(files), len(copies)))
