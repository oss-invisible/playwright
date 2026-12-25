"""Writes the /hdx hunt files and puts them between the files of the part: four hunt files, one file of the part.

Each lane starts the files of the part at its own place, so that the twelve lanes together carry all of them."""
import pathlib, sys

BODY = """import pytest
from test_a_page_that_moves_on_e2e import _browser, _on_failure, evidence, page, site
from test_a_page_that_moves_on_e2e import _hdx_case as _case

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize("n", range(8))
def test_hunt_hdx(page, site, engine_reaches, evidence, n):
    with _on_failure(evidence):
        _case(page, site, "/hdx", engine_reaches)
"""
args, lane = pathlib.Path(sys.argv[1]), int(sys.argv[2])
load = args.read_text(encoding="utf-8").split()
cut = (lane - 1) * 5 % len(load)
load = load[cut:] + load[:cut]
hunt = []
for k in range(240):
    name = "tests/test_zz_hunt_hdx_%03d_e2e.py" % k
    pathlib.Path(name).write_text(BODY, encoding="utf-8", newline="\n")
    hunt.append(name)
lines = ["--no-loadscope-reorder"]
while hunt:
    lines += hunt[:4] + load[:1]
    hunt, load = hunt[4:], load[1:]
args.write_text("\n".join(lines + load) + "\n", encoding="utf-8", newline="\n")
print(len(lines + load), "arguments")
