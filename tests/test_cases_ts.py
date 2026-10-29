"""Run: uv run python tests/test_cases_ts.py"""
import contextlib, io, json, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import cases_ts


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


def main():
    d = Path(tempfile.mkdtemp())
    case = lambda i: {"id": f"TC-buy-000{i}", "small": f"c{i}", "expected": ["A"]}
    src = d / "cases.json"
    src.write_text(json.dumps({"sheet": "Testcase_Buy", "cases": [case(i) for i in range(1, 5)]}))

    # subset: only the asked cases, in the asked order, other top-level keys kept (a parallel authoring agent's group)
    out = d / "dry-g1" / "cases.json"
    quiet(cases_ts.subset, src, out, "TC-buy-0003, TC-buy-0001")
    got = json.loads(out.read_text())
    assert got["sheet"] == "Testcase_Buy" and [c["id"] for c in got["cases"]] == ["TC-buy-0003", "TC-buy-0001"], got
    quiet(cases_ts.subset, src, d / "list.json", ["TC-buy-0002"])
    assert [c["id"] for c in json.loads((d / "list.json").read_text())["cases"]] == ["TC-buy-0002"]

    # an id that is not in cases.json is refused, and nothing is written
    try:
        quiet(cases_ts.subset, src, d / "bad.json", "TC-buy-0001,TC-buy-0009")
    except ValueError as e:
        assert "TC-buy-0009" in str(e), e
    else:
        raise AssertionError("unknown id accepted")
    assert not (d / "bad.json").exists()
    print("ok")


if __name__ == "__main__":
    main()
