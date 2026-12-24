"""The census image writes each file once: a ``chmod`` in a later layer copies the file whole, and doubled the engine filled the runner's disk."""
from __future__ import annotations

from pathlib import Path

DOCKERFILE = Path(__file__).resolve().parent.parent / "ci" / "linux-images" / "Dockerfile"
#: The folders of the context that are too big to be written twice.
BIG = ("engine", "ref")


def _instructions():
    lines = [line for line in DOCKERFILE.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#")]
    return [line for line in "\n".join(lines).replace("\\\n", " ").splitlines() if line.strip()]


def test_no_later_layer_opens_the_engine_or_the_retail_again():
    steps = _instructions()
    assert not [s for s in steps if s.startswith("COPY") and any('"%s/"' % name in s for name in BIG)]
    for name in BIG:
        written = [i for i, s in enumerate(steps) if '"$ROOT/%s/"' % name in s]
        assert len(written) == 1, (name, written)
        opened = steps[written[0]].partition("chmod -R a+rwX")[2]
        assert '"$ROOT/%s"' % name in opened, (name, steps[written[0]])
        for later in steps[written[0] + 1:]:
            again = later.partition("chmod -R")[2]
            assert '"$ROOT"' not in again and '"$ROOT/%s' % name not in again, (name, later)
