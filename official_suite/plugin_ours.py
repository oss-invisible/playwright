"""`-p plugin_ours`: the suite runs on the wrapper's client, launch and server."""
import json
import os
import subprocess
import sys

import ours

ours.install()

HERE = os.path.dirname(os.path.abspath(__file__))


class OursRemoteServer:
    def __init__(self, browser_name, launch_server_options, tmpfile):
        tmpfile.write_text(json.dumps(launch_server_options))
        self.process = subprocess.Popen([sys.executable, os.path.join(HERE, "remote_server.py"), str(tmpfile)],
                                        stdout=subprocess.PIPE, stderr=sys.stderr)
        self.ws_endpoint = self.process.stdout.readline().decode().strip()
        self.process.stdout.close()

    def kill(self):
        if self.process.poll() is not None:
            return
        self.process.kill()
        self.process.wait()


def pytest_collection_modifyitems(session, config, items):
    sys.modules["tests.conftest"].RemoteServer = OursRemoteServer


def pytest_report_header(config):
    import playwright

    return f"playwright is {playwright.__file__} (wrapper client), seed {ours.SEED}"
