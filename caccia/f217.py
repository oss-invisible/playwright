"""Hunt (never merged): the two popup tests in a loop until one loses a click or the budget is spent."""
import os
import subprocess
import sys
import time

FILES = ["tests/test_the_zone_follows_the_exit_against_retail_e2e.py",
         "tests/test_an_exit_change_and_a_persona_file_change_in_one_session_are_read_by_every_surface_e2e.py"]
end = time.monotonic() + float(os.environ["SPEND_S"])
done = hits = 0
while time.monotonic() < end and hits < 2:
    r = subprocess.run([sys.executable, "-m", "pytest", *FILES, "-m", "e2e", "-k", "not retail", "-o", "addopts=", "-p", "no:cacheprovider",
                        "-p", "no:rerunfailures", "-q", "-s", "-rfEs"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    done += 1
    lost = [line for line in r.stdout.splitlines() if "F217 " in line]
    print("round %d exit %d f217 lines %d: %s" % (done, r.returncode, len(lost), r.stdout.strip().splitlines()[-1]), flush=True)
    if r.returncode != 0 or lost:
        hits += 1
        print("\n".join(lost), flush=True)
        print(r.stdout[-60000:], flush=True)
    if done == 1 and r.returncode != 0 and not lost and "passed" not in r.stdout:
        sys.exit(2)
print("F217-SUMMARY rounds=%d red_rounds=%d" % (done, hits), flush=True)
