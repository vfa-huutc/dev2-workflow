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


def lines(x):
    return [l.lstrip("- ").strip() for l in x.split("\n") if l.strip()] if isinstance(x, str) else list(x or [])


def main(src, out):
    cases = [c for c in json.loads(Path(src).read_text())["cases"] if not c.get("obsolete")]
    d = {c["id"]: {"title": f'{c["id"]} {str(c["small"]).strip()}', "expected": lines(c.get("expected"))} for c in cases}
    prefix = re.sub(r"\d{4}$", "", cases[0]["id"]) if cases else "TC-"
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(
        "// GENERATED from cases.json by dev2-workflow (scripts/cases_ts.py) — do not edit by hand.\n"
        "export const CASES: Record<string, { title: string; expected: string[] }> = "
        + json.dumps(d, indent=1, ensure_ascii=False) + ";\n"
        f"/** tc('0007') -> case {prefix}0007 */\nexport const tc = (n: string) => {{\n"
        f"  const c = CASES[`{prefix}${{n}}`];\n  if (!c) throw new Error(`no case {prefix}${{n}} in cases.json`);\n  return c;\n}};\n")
    print(f"{len(d)} cases -> {Path(out).resolve()}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
