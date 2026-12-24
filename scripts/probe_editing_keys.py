"""Probe: why the retail half of the editing keys test loses the keys of its last contenteditable cases."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))

import test_the_editing_keys_move_as_on_retail_windows_e2e as keys
from _fission_frames import Sites
from _retail_reference import RetailDriver, RetailSession, retail_executable

STATE = ("(document.hasFocus() ? 'F' : 'noF') + ' ' + (document.activeElement && document.activeElement.id) + ' ' + window.read('c')"
         " + ' rc=' + getSelection().rangeCount")


def run(url, reads_focus, label):
    with RetailSession(retail_executable(), 1.0, reads_focus=reads_focus) as session:
        driver = RetailDriver(session)
        driver.goto(url)

        def press(chord):
            names = [keys._WEBDRIVER_KEYS.get(k, k) for k in chord.split("+")]
            actions = [{"type": "keyDown", "value": k} for k in names] + [{"type": "keyUp", "value": k} for k in reversed(names)]
            session.call("content", "WebDriver:PerformActions", {"actions": [{"type": "key", "id": "kb", "actions": actions}]})
            if traced[0]:
                print(label, "  after", chord, "|", driver.eval(STATE), flush=True)

        traced = [False]

        def evaluate(expression):
            if expression.startswith("window.prep"):
                traced[0] = expression.startswith("window.prep('c', true")
                result = driver.eval(expression)
                if traced[0]:
                    print(label, " prep |", driver.eval(STATE), flush=True)
                return result
            return driver.eval(expression)

        seen = keys._measure(evaluate, press)
    expected = keys.json.loads(keys.RECORD.read_text(encoding="utf-8"))["readings"]
    print(label, "DIFF", keys._differences(seen, expected), flush=True)


if __name__ == "__main__":
    with Sites() as sites:
        url = keys._served(sites)
        for i in range(int(sys.argv[2])):
            label = "%s-%s-%d" % (sys.argv[1], sys.argv[3], i)
            try:
                run(url, sys.argv[1] == "nofocusmode", label)
            except Exception as error:
                print(label, "ERROR", repr(error)[:300], flush=True)
