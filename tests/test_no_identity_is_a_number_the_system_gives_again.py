"""Nothing new in ``tests/`` or ``scripts/`` identifies a thing by a number the system gives again.

A port, a process, a thread and an ``id()`` are free again when their owner ends: cases of that class were
corrected one by one, and each came back as a red that was not there or a reading given to another process.
The forms are in ``_identity_by_number.py``; the ones that are right are listed, with why, in
``gates/identity_by_number_exceptions.json``. The list says the exact count of each file and rule, so a new
occurrence is red and so is a line of the list that no longer has its occurrence.
"""
from __future__ import annotations

import json

import pytest

import _identity_by_number as identity


@pytest.mark.parametrize("source, rule", [
    ("seen.add(id(connection))", "id"),
    ("alive = psutil.pid_exists(kid)", "pid-exists"),
    ("os.kill(pid, 0)", "by-number"),
    ("os.killpg(group, signal.SIGKILL)", "by-number"),
    ("alive = psutil.pid_exists", "pid-exists"),
    ("seen.add(threading.current_thread().ident)", "thread-number"),
    ("psutil.Process(pid).kill()", "by-number"),
    ("name = psutil.Process(int(line)).name()", "by-number"),
    ("mine = threading.get_ident()", "thread-number"),
    ("number = worker.native_id", "thread-number"),
    ("before = {t.ident for t in threading.enumerate()}", "thread-number"),
    ("seen.add(thread.ident)", "thread-number"),
    ("new = thread.ident not in before", "thread-number"),
    ("mine = [c for c in table if c.laddr.port == peer]", "port-alone"),
    ("mine = [c for c in table if c.raddr.port == peer]", "port-alone"),
])
def test_each_form_of_an_identity_by_number_is_found(source, rule):
    assert [found for found, _ in identity.occurrences(source)] == [rule]


@pytest.mark.parametrize("source", [
    "process = psutil.Process(pid)",                       # kept: the object holds the birth time
    "mine = psutil.Process(os.getpid()).children()",       # this process
    "process.kill()",
    "asked.add(query.ident)",                              # the number of a DNS question
    "assert answer.ident == query.ident",
    "assert url.port == 443",                              # not an end of a connection
    "born = [t for t in made if t.ident is not None]",     # whether it has started
    "seen.add(connection)",
])
def test_the_forms_that_identify_nothing_by_number_are_left_alone(source):
    assert list(identity.occurrences(source)) == []


def test_the_suite_identifies_by_number_only_where_the_list_says_why():
    listed = json.loads(identity.EXCEPTIONS.read_text(encoding="utf-8"))
    allowed = {(path, rule): count for path, rules in listed.items() for rule, (count, _) in rules.items()}
    found = dict(identity.counts())
    differences = ["%s %s: %d in the code, %d in the list" % (path, rule, found.get((path, rule), 0), allowed.get((path, rule), 0))
                   for path, rule in sorted(set(found) | set(allowed)) if found.get((path, rule), 0) != allowed.get((path, rule), 0)]
    assert not differences, ("keep the object itself (a psutil.Process made once, a Popen, the thread), or the number with what makes it one "
                             "(the birth time, both ends of the connection); an occurrence that is right goes in %s with why: %s"
                             % (identity.EXCEPTIONS.name, "; ".join(differences)))
    assert all(why.strip() for rules in listed.values() for _, why in rules.values()), "every line of the list says why"
