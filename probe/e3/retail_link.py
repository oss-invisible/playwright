"""The retail browser opened from a link: a profile used once before, nobody driving it."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import time

from _retail_reference import RetailSession, retail_executable

__all__ = ["OpenedFromALink", "retail_executable"]

#: Seconds the first use of the retail profile lasts, once its driver is answered.
FIRST_USE = 10


class OpenedFromALink(RetailSession):
    """The retail browser as a person meets it: a profile used once before, nobody driving it, the address on its command
    line, which is what a link does."""

    def __init__(self, executable: str, prefs) -> None:
        super().__init__(executable, 1.0, prefs=prefs)
        self.warm = True
        self._used = False
        self._links = []
        self._bus = None
        self.said_by_the_links = tempfile.TemporaryFile()  # noqa: SIM115 -- closed by __exit__

    def __enter__(self):
        super().__enter__()
        if sys.platform.startswith("linux"):
            # A person's desktop has a session bus, and on Linux a second link reaches the running Firefox over it.
            self._bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--nopidfile", "--print-address=1"],
                                         stdout=subprocess.PIPE, text=True)
            self._env = dict(self._env, DBUS_SESSION_BUS_ADDRESS=self._bus.stdout.readline().strip())
        return self

    def _launch(self, env, extra=()) -> None:
        if not self._used:
            super()._launch(env, extra)          # the first use of the profile, over Marionette
            time.sleep(FIRST_USE)
            self._used = True
        self._env = env                          # the launch after it is the link's

    def open(self, url: str) -> None:
        command = [self.executable, "-profile", self._profile, url]
        if sys.platform == "win32" and self._process is None:
            command.insert(1, "-wait-for-browser")
        link = subprocess.Popen(command, env=self._env, stdout=self.said_by_the_links, stderr=self.said_by_the_links)
        self._links.append(link)
        if self._process is None:
            self._process = link

    def __exit__(self, *exc) -> None:
        super().__exit__(*exc)
        for link in self._links:
            link.wait(60)
        if self._bus is not None:
            self._bus.terminate()
            self._bus.wait(60)
        self.said_by_the_links.close()

    def last_words(self):
        self.said_by_the_links.seek(0)
        return self.said_by_the_links.read().decode("utf-8", "replace").splitlines()[-4:]
