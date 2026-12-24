"""The one file of the probe, run in the upstream suite as official_suite/run.py runs a file of it. The result is not the verdict."""
import subprocess
import sys

subprocess.run([sys.executable, "-m", "pytest", "tests/async/test_probe_f261.py", "--browser", "firefox", "--timeout", "90", "-q",
                "--tb=line", "-p", "no:rerunfailures", *sys.argv[1:]], cwd="suite", timeout=600)
