"""A server that duplicates or loses one report of one load (MUTANT=dup:N or drop:N): the test must be red."""
import os


def pytest_collection_modifyitems(items):
    mode, load = os.environ["MUTANT"].split(":")
    for item in items:
        server = item.module._Server
        real = server.record
        done = []

        def record(self, n, report, real=real):
            if n == int(load) and not done:
                done.append(1)
                print("MUTANT", mode, n, report)
                if mode == "drop":
                    return
                real(self, n, report)
            real(self, n, report)

        server.record = record
