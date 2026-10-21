"""Run: uv run python tests/test_spec_diff.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import spec_diff


def main():
    old = [("A1", "Title"), ("B3", "remark_code"), ("H3", "48"), ("B4", "rule A"), ("B5", "rule B"), ("B6", "obsolete rule")]
    # new: a row inserted at top (everything shifts by 1), 48 → 49, a rule added, a rule removed
    new = [("A1", "Title"), ("A2", "[v1.5] change note"), ("B4", "remark_code"), ("H4", "49"), ("B5", "rule A"),
           ("B6", "rule A2 (new)"), ("B7", "rule B")]
    d = spec_diff.diff(old, new)
    assert d["changed"] == [{"old_ref": "H3", "new_ref": "H4", "old": "48", "new": "49"}], d["changed"]
    assert {x["new"] for x in d["added"]} == {"[v1.5] change note", "rule A2 (new)"}, d["added"]
    assert d["removed"] == [{"old_ref": "B6", "old": "obsolete rule"}], d["removed"]
    assert d["moved"] == 3  # remark_code, rule A, rule B only moved — not reported as changes
    print("ok")


if __name__ == "__main__":
    main()
