#!/usr/bin/env bash
# The judge of this branch on the readings of one system, against retail alone (scripts/ci_two_looks.py of this branch nets nothing).
set -euo pipefail
system="$1"
readings="$2"
python3 - "$system" <<'PY'
import json, sys
config = json.load(open("ci/two-looks.json"))
config["cases"] = {name: value for name, value in config["cases"].items() if name.startswith(sys.argv[1] + "/")}
json.dump(config, open("/tmp/two-looks-" + sys.argv[1] + ".json", "w"))
PY
python3 scripts/ci_two_looks.py first --config "/tmp/two-looks-$system.json" --readings "$readings" --branch "/tmp/two-looks-$system.json"
