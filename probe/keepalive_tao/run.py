"""Probe (branch only): the keepalive page and the TAO page of the web platform tests on four arms of one job. Measures, judges nothing.

    python probe/keepalive_tao/run.py --wpt wpt --venv <venv> --arms <arms.json> --out <dir> --passes N --shard K [--smoke]

Arms: ``retail`` the stock Firefox of the job; ``ours`` the product (the repacked engine of arms.py, unchanged) driven by the client; ``m-ours`` the same binary driven as retail is, with
no Juggler pipe, with the profile and the environment the product launches with; ``off`` the product on the engine whose Juggler has no network listener (arms.py).
The runner of the web bank is used as it is (wpt_bank/run.py): the server, the trust in its CA, one browser per pass and arm, the guard of a page.

Pages of a pass (one browser): the page the bank runs before the keepalive one, the keepalive page, the TAO page, and a variant of the keepalive page, written here from its files,
where the parent listens for the message of the iframe before the iframe is in the document and fails the sub-test if the message came before the load event.
The variant and the original change places from one pass to the next.
"""
import argparse
import contextlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "wpt_bank"))
sys.path.insert(0, str(ROOT / "tests"))
import run as bank  # noqa: E402  wpt_bank/run.py

cells, retail = bank.cells, bank.retail

ARMS = ("retail", "ours", "m-ours", "off")

IMG = "/content-security-policy/img-src/img-src-none-blocks-css-background-image.html"
KEEPALIVE = "/fetch/api/redirect/redirect-keepalive.https.any.html"
EARLY = "/fetch/api/redirect/redirect-keepalive-early.https.any.html"
TAO = "/resource-timing/object-not-found-after-TAO-cross-origin-redirect.html"

LISTEN_AFTER = """    document.body.appendChild(iframe);
    await iframeLoaded(iframe);
    assert_equals(await getTokenFromMessage(), tokenToStash);
    if (unloadIframe) {
      iframe.remove();
    }

    assertStashedTokenAsync(
        desc, tokenToStash, {expectTokenExist: expectFetchSucceed});
  }, `${desc}; setting up`);
"""

LISTEN_BEFORE = """    const order = [];
    const message = new Promise(resolve => window.addEventListener('message', event => {
      order.push('message');
      resolve(event.data);
    }, {once: true}));
    iframe.addEventListener('load', () => order.push('load'), {once: true});
    document.body.appendChild(iframe);
    await iframeLoaded(iframe);
    assert_equals(await message, tokenToStash);
    if (unloadIframe) {
      iframe.remove();
    }

    assertStashedTokenAsync(
        desc, tokenToStash, {expectTokenExist: expectFetchSucceed});
    assert_equals(order[0], 'load', 'the message came before the load of the iframe');
  }, `${desc}; setting up`);
"""


def replaced(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise SystemExit("FAIL probe: %d places for %r" % (text.count(old), old[:70]))
    return text.replace(old, new)


def early_variant(wpt: Path) -> None:
    api = wpt / "fetch" / "api"

    def read(path):
        return path.read_text(encoding="utf-8").replace("\r\n", "\n")

    helper = replaced(read(api / "resources" / "keepalive-helper.js"), LISTEN_AFTER, LISTEN_BEFORE)
    (api / "resources" / "keepalive-helper-early.js").write_text(helper, encoding="utf-8", newline="\n")
    page = replaced(read(api / "redirect" / "redirect-keepalive.https.any.js"), "// META: script=../resources/keepalive-helper.js\n", "// META: script=../resources/keepalive-helper-early.js\n")
    (api / "redirect" / "redirect-keepalive-early.https.any.js").write_text(page, encoding="utf-8", newline="\n")


@contextlib.contextmanager
def product(arm: dict, trust_model: Path, dpr: float):
    """The client on the engine of <arm>, with the seal of that engine."""
    before = os.environ.get("INVISIBLE_SEAL_FILE"), bank.ENGINE
    os.environ["INVISIBLE_SEAL_FILE"], bank.ENGINE = arm["seal"], arm["binary"]
    try:
        with bank.ours(trust_model, dpr) as go:
            yield go
    finally:
        seal, bank.ENGINE = before
        if seal is None:
            os.environ.pop("INVISIBLE_SEAL_FILE", None)
        else:
            os.environ["INVISIBLE_SEAL_FILE"] = seal


def capture(arm: dict, trust_model: Path, dpr: float) -> dict:
    """The profile, the arguments and the environment the product launches with, taken where the client would start the process."""
    from invisible_core.juggler import connection

    kept = Path(tempfile.mkdtemp(prefix="probe-declared-")) / "profile"
    got = {"profile": str(kept)}

    def take(executable, argv, env):
        old = argv[argv.index("-profile") + 1]
        shutil.copytree(old, kept, ignore=shutil.ignore_patterns(".owner.lock", "parent.lock", ".parentlock", "lock"))
        got.update(executable=str(executable), argv=[str(a) for a in argv], env=dict(env), old=str(old))
        raise RuntimeError("probe: the launch is taken here")

    original = connection._spawn_windows, connection._spawn_posix
    connection._spawn_windows = connection._spawn_posix = take
    try:
        with product(arm, trust_model, dpr):
            pass
    except Exception:  # noqa: BLE001
        if "env" not in got:
            raise
    finally:
        connection._spawn_windows, connection._spawn_posix = original
    # Names only: the environment of a job holds its token.
    changed = sorted(name for name, value in got["env"].items() if os.environ.get(name) != value)
    print("m-ours: arguments of the product %s" % ["<profile>" if a == got["old"] else a for a in got["argv"][1:]], flush=True)
    print("m-ours: names of the environment the product adds or changes %s" % changed, flush=True)
    print("m-ours: files of its profile %s" % sorted(p.name for p in kept.iterdir()), flush=True)
    return got


class Declared(bank.Retail):
    """Our binary driven as retail is: Marionette and no Juggler pipe, with what the product declares."""

    def __init__(self, declared: dict, dpr: float, trust_model: Path) -> None:
        super().__init__(declared["executable"], dpr, trust_model)
        self.declared = declared

    def __enter__(self):
        given = self.declared
        try:
            self._profile = tempfile.mkdtemp(prefix="probe-declared-run-")
            shutil.copytree(given["profile"], self._profile, dirs_exist_ok=True)
            user = Path(self._profile, "user.js")
            user.write_text(retail._user_js(retail.PROFILE_PREFS) + user.read_text(encoding="utf-8") + "\n"
                            + retail._user_js({"marionette.port": 0, "remote.prefs.recommended": False}), encoding="utf-8")
            self._display = bank.OwnDisplay().__enter__()
            env = {name: value.replace(given["old"], self._profile) for name, value in given["env"].items() if name not in ("DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "INVPW_DESKTOP")}
            env = self._display.environ(env)
            env.update(MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1", MOZ_CRASHREPORTER_DISABLE="1")
            log = bank.webfont_probe.open_launch_log(self._profile, self.executable, env)
            try:
                self._process = subprocess.Popen([self.executable, "-no-remote", "-profile", self._profile] + bank.MARIONETTE_ARGS + ["about:blank"], env=env, stdout=log, stderr=log)
            finally:
                log.close()
            port = bank.webfont_probe.marionette_active_port(Path(self._profile), timeout=120)
            self._marionette = bank.webfont_probe._Marionette(port)
            self._marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {"pageLoadStrategy": "none"}}})
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self


def sides(arms: dict, declared: dict) -> dict:
    @contextlib.contextmanager
    def m_ours(trust_model, dpr):
        with Declared(declared, dpr, trust_model) as session:
            yield session.go

    return {"retail": bank.real,
            "ours": lambda trust_model, dpr: product(arms["ours"], trust_model, dpr),
            "m-ours": m_ours,
            "off": lambda trust_model, dpr: product(arms["off"], trust_model, dpr)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wpt", required=True, type=Path)
    parser.add_argument("--venv", required=True, type=Path)
    parser.add_argument("--arms", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--passes", required=True, type=int)
    parser.add_argument("--shard", required=True, type=int)
    parser.add_argument("--smoke", action="store_true", help="red if a page of any arm gave no report")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    system = platform.system().lower()
    arms = json.loads(args.arms.read_text(encoding="utf-8"))
    early_variant(args.wpt)
    work = Path(tempfile.mkdtemp(prefix="probe-keepalive-"))
    reports = work / "reports"
    reports.mkdir()
    trust_model = work / "trust"
    cells.prepare_trust_model(retail.retail_executable(), str(args.wpt / "tools" / "certs" / "cacert.pem"), trust_model)
    silent = []
    with bank.server(args.wpt.resolve(), args.venv, reports, args.out / f"server-{system}-{args.shard}.log"), \
            open(args.out / f"results-{system}-{args.shard}.jsonl", "w", encoding="utf-8") as results:
        from invisible_playwright import InvisiblePlaywright

        os.environ["INVISIBLE_SEAL_FILE"] = arms["ours"]["seal"]
        with InvisiblePlaywright(seed=bank.SEED, binary_path=arms["ours"]["binary"], headless=True, timezone=bank.ZONE, locale=bank.LANGUAGE) as browser:
            dpr = browser.new_page().evaluate("devicePixelRatio")
        del os.environ["INVISIBLE_SEAL_FILE"]
        print(f"device pixel ratio of ours: {dpr}", flush=True)
        bank.SIDES.clear()
        bank.SIDES.update(sides(arms, capture(arms["ours"], trust_model, dpr)))
        retail_seconds: dict = {}
        for turn in range(args.passes):
            number = args.shard * args.passes + turn
            pair = (KEEPALIVE, EARLY) if number % 2 == 0 else (EARLY, KEEPALIVE)
            pages = [IMG, pair[0], TAO, pair[1]]
            start = number % len(ARMS)
            for side in ARMS[start:] + ARMS[:start]:
                begun = time.monotonic()

                def record(url, seconds, report, outcome):
                    results.write(json.dumps({"system": system, "arm": side, "pass": number, "position": pages.index(url), "url": url,
                                              "seconds": round(seconds, 2), "report": report, "outcome": outcome}) + "\n")
                    results.flush()
                    if report is None:
                        silent.append((side, url, outcome))
                    elif side == "retail":
                        retail_seconds.setdefault(url, seconds)

                bank.one_pass(side, [{"url": url, "timeout": None} for url in pages], trust_model, dpr, reports, record, retail_seconds)
                print(f"pass {number} {side}: {time.monotonic() - begun:.0f} s", flush=True)
    for side, url, outcome in silent:
        print(f"no report: {side} {url} {outcome}", flush=True)
    if args.smoke and silent:
        raise SystemExit("FAIL probe: %d pages gave no report" % len(silent))
    return 0


if __name__ == "__main__":
    sys.exit(main())
