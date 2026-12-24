import os

import pytest


@pytest.fixture(scope="session")
def firefox_binary():
    return os.environ["FF"]
