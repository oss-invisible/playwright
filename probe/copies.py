"""Writes 12 test files that run the /hdx case 8 times each, with the failure evidence, and adds them to the part's files."""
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
args = pathlib.Path(sys.argv[1])
lines = args.read_text(encoding="utf-8").split()
for k in range(12):
    name = "tests/test_zz_hunt_hdx_%02d_e2e.py" % k
    pathlib.Path(name).write_text(BODY, encoding="utf-8", newline="\n")
    # spread through the part, so the copies run while the other files do
    lines.insert(min(len(lines), 1 + k * max(1, len(lines) // 13)), name)
args.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
print(len(lines), "arguments")
