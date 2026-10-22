# /// script
# requires-python = ">=3.10"
# ///
"""cases.json -> specs/<feature>/cases.gen.ts: exact test titles + Expected lines, so specs never retype ids or text.

  uv run cases_ts.py <cases.json> <tests.repo>/tests/e2e-playwright/specs/<feature>/cases.gen.ts

In a spec:  import { tc } from './cases.gen';
            test(tc('0007').title, async ({ page }) => { await expectation(tc('0007').expected[0], …) });
test-run step 4 re-runs it before every run (cases.json may have changed); the file is generated, never edited by hand.
"""
import json, re, sys
from pathlib import Path
from contracts import case_revision, validate_cases


def lines(x):
    return [l.removeprefix("- ").strip() for l in x.split("\n") if l.strip()] if isinstance(x, str) else list(x or [])


def main(src, out):
    data = json.loads(Path(src).read_text())
    validate_cases(data)
    cases = [c for c in data["cases"] if not c.get("obsolete")]
    prefixes = {re.sub(r"\d{4}$", "", c["id"]) for c in cases}
    if len(prefixes) > 1 or any(not re.fullmatch(r"TC-.+-\d{4}", c["id"]) for c in cases):
        raise ValueError("cases.gen.ts needs one feature with TC-<feature>-<nnnn> ids")
    d = {c["id"]: {"title": f'{c["id"]} {str(c.get("small", "")).strip()}', "expected": lines(c.get("expected")),
                   "case_revision": case_revision(c)} for c in cases}
    prefix = re.sub(r"\d{4}$", "", cases[0]["id"]) if cases else "TC-"
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(
        "// GENERATED from cases.json by dev2-workflow (scripts/cases_ts.py) — do not edit by hand.\n"
        "export const CASES: Record<string, { title: string; expected: string[]; case_revision: string }> = "
        + json.dumps(d, indent=1, ensure_ascii=False) + ";\n"
        f"/** tc('0007') -> case {prefix}0007 */\nexport const tc = (n: string) => {{\n"
        f"  const c = CASES[`{prefix}${{n}}`];\n  if (!c) throw new Error(`no case {prefix}${{n}} in cases.json`);\n  return c;\n}};\n")
    print(f"{len(d)} cases -> {Path(out).resolve()}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
