#!/usr/bin/env python3
"""The test of the leaves with nothing declared as differing: `strict.py <wrapper>` writes tests/test_strict_leaves_e2e.py from the test of that wrapper.

The candidate has its own list of leaves that are not yet those of retail (F367). The list is emptied here and nowhere else in the file, so one
round says both whether the declared leaves are now equal to retail and, when they are not, which ones still differ.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

tests = Path(sys.argv[1]) / "tests"
source = (tests / "test_the_text_leaves_are_those_of_retail_e2e.py").read_text(encoding="utf-8")
source, one = re.subn(r"(?ms)^OURS_DIFFERS = \{$.*?^\}$", 'OURS_DIFFERS = {"1.0": set(), "1.5": set()}', source)
source, two = re.subn(r"(?m)^OURS_DIFFERS_BLENDED = .*$", "OURS_DIFFERS_BLENDED = set()", source)
if (one, two) != (1, 1):
    raise SystemExit("the declared lists were not found as expected: %d and %d" % (one, two))
(tests / "test_strict_leaves_e2e.py").write_text(source, encoding="utf-8")
print("wrote tests/test_strict_leaves_e2e.py")
