import merge
import run

CASE = '<testsuites><testsuite><testcase classname="c" name="{name}">{body}</testcase></testsuite></testsuites>'


def artifact(root, side, rep, name, body):
    folder = root / f"r-{side}-linux-{rep}-0"
    folder.mkdir()
    (folder / "a.xml").write_text(CASE.format(name=name, body=body))


def test_merge_kinds(tmp_path):
    for rep in (1, 2):
        artifact(tmp_path, "stock", rep, "t", "")
        artifact(tmp_path, "ours", rep, "t", '<failure message="no\nway"/>')
    results, broken = merge.collect(tmp_path)
    rows, totals = merge.merge(results, [1, 2])
    assert rows == [["linux", "different", "c::t", "passed,passed", "failed,failed", "no way"]]
    assert totals["linux"]["total"] == 1 and not broken


def test_judge():
    assert merge.judge(["passed", "failed"], ["passed", "passed"]) == "unstable"
    assert merge.judge(["failed", "failed"], ["passed", "passed"]) == "ours_passes_stock_not"
    assert merge.judge(["skipped", "skipped"], ["skipped", "skipped"]) == "same"
    assert merge.judge(["passed", "passed"], ["missing", "missing"]) == "different"


def test_part_is_a_function_of_the_name():
    assert [run.part_of("tests/sync/test_a.py", 8) for _ in range(3)].count(run.part_of("tests/sync/test_a.py", 8)) == 3
    assert {run.part_of(f"tests/sync/test_{i}.py", 8) for i in range(200)} == set(range(8))
