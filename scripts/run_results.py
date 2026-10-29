# /// script
# requires-python = ">=3.10"
# ///
"""Turn a Playwright JSON report into results.json + evidence, then into a static HTML report.

  uv run run_results.py collect <run_dir> <cases.json> [--meta meta.json] [--only TC-a-0001,TC-a-0002]
  uv run run_results.py report  <run_dir> [--trace trace.json]
  uv run run_results.py verdicts <run_dir> <verdicts.json> [<verdicts-2.json> …]   # expectation-verifier output(s)
  uv run run_results.py chunks  <run_dir>   # pass 1 run in chunks: chunks/pw-report-c<n>.json -> pw-report.json
  uv run run_results.py dbdiff  <run_dir>   # before the verifier: db-diff/<TC id>.json, the rows each OK/Flaky case changed

collect reads <run_dir>/pw-report.json (pass 1) and pw-report-pass<n>.json (PW_PASS=-pass<n>) in pass order — any other
pw-report*.json name is refused — keeps execution history and writes results.json plus evidence. Successful executions start Pending;
only a verdict bound to this run, case, execution and evidence revision can produce OK/Flaky.
Recollecting keeps the verification of every case whose execution and evidence are unchanged; a changed
case loses it. Each case records the report its current result came from in "pass".
--only limits collection to those cases (a subset run, e.g. the cases a code change affects): the others are left
out of results.json instead of becoming Not test, and the report's coverage covers only the spec items they trace to.
verdicts applies every packet given (split verifiers judge disjoint batches; two packets judging one case differently are
refused). Every packet must name this run's current run_revision: after a re-run pass only the re-run cases lost their
verification, so the pass's own packet covers just those.
chunks merges the reports of a pass 1 that ran as several Playwright commands (test-run "Overlap") into pw-report.json
before collect; a case in two chunks is refused, and a pw-report.json not made from chunks is never overwritten.
meta.json (optional): {"feature", "round", "dump_date", "commits": {"FE": "...", "BE": "..."}} kept under run_metadata
(and aliased at the top level for older readers); it can never set a result key such as only or verifier.
"""
import argparse, base64, hashlib, html, json, os, re, shutil, subprocess, sys, uuid
from urllib.parse import quote
from pathlib import Path
from contracts import atomic_write_json, case_revision, content_hash, safe_path, validate_cases

TC_ID = re.compile(r"^(TC-[A-Za-z0-9_-]+?-\d{4})\b")
STATUS = {"expected": "OK", "unexpected": "NG", "flaky": "Flaky", "skipped": "Not test"}
SUCCESS = ("OK", "Flaky")
MAX_BYTES = 25 * 1024 * 1024  # Cloudflare Pages per-file limit
PASS_NAME = re.compile(r"^pw-report(?:-pass(\d+))?\.json$")  # pass 1 = pw-report.json, re-runs = PW_PASS=-pass<n>
CHUNK_NAME = re.compile(r"^pw-report-c(\d+)\.json$")  # in <run>/chunks/, outside collect's pw-report*.json glob
RESERVED = ("schema_version", "run_id", "run_revision", "run_metadata", "cases", "quarantined", "readiness", "only", "verifier", "integrity_error")


def tests(report):
    def walk(suite):
        for spec in suite.get("specs", []):
            for t in spec["tests"]:
                yield spec["title"], t
        for s in suite.get("suites", []):
            yield from walk(s)
    for s in report.get("suites", []):
        yield from walk(s)


def step_titles(steps):
    for s in steps or []:
        yield s["title"], bool(s.get("error"))
        yield from step_titles(s.get("steps"))


def strip_ansi(s):
    return re.sub(r"\x1b\[[0-9;]*m", "", s or "")


def save_attachments(result, dest, prefix):
    out = []
    used = set()
    for a in result.get("attachments", []):
        ctype = a.get("contentType", "")
        ext = {"video": ".webm", "trace": ".zip", "screenshot": ".png"}.get(a["name"]) or (
            "" if Path(a["name"]).suffix else
            {"image/png": ".png", "image/jpeg": ".jpg", "video/webm": ".webm", "application/json": ".json"}.get(ctype)
            or (".md" if a["name"] == "error-context" else ".txt" if ctype.startswith("text/") else ""))
        safe = re.sub(r"[^\w.-]+", "_", a["name"]).strip("_") or "attachment"  # names may hold s3://…/#file paths
        target = dest / f"{prefix}{safe}{ext}"
        i = 1
        while target.name in used or target.exists():
            target = dest / f"{prefix}{safe}-{i}{ext}"; i += 1
        used.add(target.name)
        source = safe_path(a["path"]) if a.get("path") else None
        if source and source.is_file():
            shutil.copyfile(source, target)
        elif "body" in a:  # an empty body is evidence too (e.g. a 0-byte output file)
            target.write_bytes(base64.b64decode(a["body"] or ""))
        else:
            out.append({"name": a["name"], "file": None, "missing": True,
                        "attempt": prefix.rstrip("-") or "final", "content_type": ctype, "sha256": None})
            continue
        out.append({"name": a["name"], "file": target.name, "attempt": prefix.rstrip("-") or "final",
                    "content_type": ctype, "sha256": file_hash(target)})
    return out


def shrink(path):
    """Keep files under the Pages limit: re-encode big videos with ffmpeg, else mark as local-only."""
    if path.stat().st_size <= MAX_BYTES:
        return True
    if path.suffix == ".webm" and shutil.which("ffmpeg"):
        tmp = path.with_suffix(".small.webm")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-b:v", "300k", str(tmp)], check=False)
        if tmp.exists() and tmp.stat().st_size <= MAX_BYTES:
            tmp.replace(path)
            return True
        tmp.unlink(missing_ok=True)
    return False


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def expected_lines(case):
    value = case.get("expected", [])
    return [x.lstrip("- ").strip() for x in value.splitlines() if x.strip()] if isinstance(value, str) else value


def execution(case, title, test):
    """Playwright 'expected' means the outcome was expected, not necessarily a passed assertion."""
    attempts = test.get("results", [])
    final = attempts[-1] if attempts else {}
    status = STATUS.get(test.get("status"), "NG")
    if status in SUCCESS and final.get("status") != "passed":
        status = "NG"
    steps = {}
    for name, failed in step_titles(final.get("steps")):
        steps[name] = steps.get(name, False) or failed  # a later duplicate step cannot erase a failure
    exps = [{"text": x, "status": ("fail" if steps[f"EXP: {x}"] else "pass") if f"EXP: {x}" in steps else "not asserted"}
            for x in expected_lines(case)]
    missing = [e["text"] for e in exps if e["status"] == "not asserted"]
    failed = [e["text"] for e in exps if e["status"] == "fail"]
    reason = next((a.get("description", "") for a in test.get("annotations", []) if a["type"] == "not-test"), "skipped") if status == "Not test" else ""
    if failed and status in SUCCESS:
        status = "NG"
    if status in SUCCESS and missing:
        status, reason = "Not test", "expectation not asserted: " + " / ".join(missing)
    wanted = f"{case['id']} {str(case.get('small', '')).strip()}".strip()
    if title.strip() != wanted:
        status, reason = "Not test", f"test title does not match the case (expected '{wanted}')"
    err = strip_ansi((final.get("error") or {}).get("message", ""))
    detail = " / ".join(l.strip() for l in err.splitlines() if re.match(r"\s*(Expected|Received)\b", l))[:300]
    note = reason or (f"NG: {failed[0]} — {detail}" if failed and detail else f"NG: {failed[0]}" if failed
                      else err.splitlines()[0][:200] if err else "")
    return {"execution_status": status, "execution_reason": reason, "execution_note": note,
            "actual": err[:2000], "expectations": exps}


def repro_html(c):
    """How to reproduce: the test case's own pre-condition / data / steps, then what the automated test did, in order
    (its STEP: actions and EXP: checks from the last attempt)."""
    snap = c.get("case_snapshot") or {}
    fields = [(label, str(snap.get(k) or "").strip()) for k, label in (("pre", "Pre-condition"), ("data", "Data"), ("steps", "Steps"))]
    case_part = "".join(f"<dt>{label}</dt><dd>{esc(v)}</dd>" for label, v in fields if v and v != "-")
    last = ((c.get("history") or [{}])[-1].get("attempts") or [{}])[-1].get("steps") or []
    did = []
    for title, failed in last:
        mark = " class=NG" if failed else ""
        if title.startswith("STEP: "):
            did.append(f"<li{mark}>{esc(title[6:])}{' — failed here' if failed else ''}</li>")
        elif title.startswith("EXP: "):
            did.append(f"<li{mark}><i>check:</i> {esc(title[5:])} {'✗' if failed else '✓'}</li>")
    if not case_part and not did:
        return ""
    return ("<h4>How to reproduce</h4>" + (f"<dl class=repro>{case_part}</dl>" if case_part else "")
            + (f"<p class=hint>What the automated test did, in order:</p><ol class=repro>{''.join(did)}</ol>" if did else "")
            + "<p class=hint>Replay it step by step: download the trace below and open it with "
              "<code>npx playwright show-trace</code> or trace.playwright.dev.</p>")


def evidence_identity(evidence):
    # Output filenames and source locations are not evidence identity. Actual bytes are.
    return [{k: e.get(k) for k in ("name", "attempt", "sha256", "content_type", "missing", "local_only")} for e in evidence]


def result_revision(case):
    keys = ("id", "title", "case_revision", "case_snapshot", "execution_status", "execution_reason", "execution_note", "actual", "expectations")
    payload = {k: case.get(k) for k in keys}
    payload["history"] = [{k: v for k, v in h.items() if k not in ("pass", "evidence")} |
                          {"evidence": evidence_identity(h["evidence"])} for h in case.get("history", [])]
    payload["evidence"] = evidence_identity(case.get("evidence", []))
    return content_hash(payload)


def run_revision(res):
    # The subset marker is part of the execution identity: a forged or edited "only" cannot keep the revision.
    return content_hash({"cases": [{"id": c["id"], "result_revision": c["result_revision"]} for c in res["cases"]],
                         "quarantined": res.get("quarantined", []), "meta": res.get("run_metadata", {}),
                         **({"only": res["only"]} if res.get("only") else {})})


def validate_run_integrity(res):
    """Run-level checks: shape, header, ids, subset marker and run revision."""
    if not isinstance(res, dict) or not isinstance(res.get("cases"), list) or any(not isinstance(c, dict) for c in res["cases"]):
        raise ValueError("malformed results.json: expected an object whose cases are objects; collect again")
    if res.get("schema_version") != 2 or not res.get("run_id") or not res.get("run_revision"):
        raise ValueError("legacy or incomplete results; collect again before verification")
    ids = [c.get("id") for c in res["cases"]]
    if any(not isinstance(tc, str) or not TC_ID.fullmatch(tc) for tc in ids):
        raise ValueError("invalid case ID in results")
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate case IDs in results")
    if "only" in res and (not isinstance(res["only"], list) or len(set(res["only"])) != len(res["only"]) or set(res["only"]) != set(ids)):
        raise ValueError("subset marker (only) does not name exactly the collected cases; collect again")
    unbound = [tc for tc, c in zip(ids, res["cases"]) if not isinstance(c.get("result_revision"), str)]
    if unbound:
        raise ValueError(f"{', '.join(unbound)}: no result_revision; collect again")
    if run_revision(res) != res["run_revision"]:
        raise ValueError("run revision mismatch; collect again")


def validate_case_integrity(res, c, root):
    """One case: snapshot/result revisions, evidence bytes and the verdict binding behind a successful status."""
    tc = c.get("id")
    try:
        if case_revision(c["case_snapshot"]) != c["case_revision"] or result_revision(c) != c["result_revision"]:
            raise ValueError(f"{tc}: result or case revision mismatch; collect again")
        evidence = c["evidence"] + [e for h in c.get("history", []) for e in h["evidence"]]
        execution_status, status = c["execution_status"], c["status"]
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"{tc}: incomplete result ({type(exc).__name__}: {exc}); collect again") from exc
    for e in evidence:
        if e.get("missing") or e.get("local_only"):
            continue  # already unavailable at collection; confirmation checks this separately
        if e.get("file") and Path(e["file"]).name != e["file"]:
            raise ValueError(f"{tc}: invalid evidence filename")
        path = safe_path(root / tc / (e.get("file") or ""))
        if not e.get("file") or not path.is_file() or file_hash(path) != e.get("sha256"):
            raise ValueError(f"{tc}: evidence missing or changed; collect again")
    verification = c.get("verification") if isinstance(c.get("verification"), dict) else {}
    if status in SUCCESS and not (
        verification.get("verdict") == "confirmed" and verification.get("run_revision") == res["run_revision"]
        and verification.get("result_revision") == c["result_revision"] and verification.get("case_revision") == c["case_revision"]
        and verification.get("run_id") == res["run_id"]
    ):
        raise ValueError(f"{tc}: successful result is not verified for this revision")
    wanted_status = execution_status if verification.get("verdict") == "confirmed" or execution_status not in SUCCESS else "Pending"
    if status != wanted_status:
        raise ValueError(f"{tc}: status does not match execution and verification")


def validate_result_integrity(res, run_dir):
    """Fail closed before consuming a saved run or applying a verifier decision."""
    validate_run_integrity(res)
    root = safe_path(run_dir) / "report" / "evidence"
    for c in res["cases"]:
        validate_case_integrity(res, c, root)


def integrity_problems(res, run_dir):
    """{case index: error}. A run-level error names every case; otherwise only the failing cases (the rest keep their verdict)."""
    try:
        validate_run_integrity(res)
        root = safe_path(run_dir) / "report" / "evidence"
    except (ValueError, KeyError) as exc:
        return dict.fromkeys(range(len(res["cases"]) if isinstance(res, dict) and isinstance(res.get("cases"), list) else 0), str(exc))
    problems = {}
    for i, c in enumerate(res["cases"]):
        try:
            validate_case_integrity(res, c, root)
        except (ValueError, KeyError) as exc:
            problems[i] = str(exc)
    return problems


def update_readiness(res):
    res["readiness"] = {"ready": bool(res["cases"]) and all(c["status"] == "OK" for c in res["cases"]) and not res.get("quarantined"),
                        "verified": sum(c.get("verification", {}).get("verdict") == "confirmed" for c in res["cases"]),
                        "pending": sum(c["status"] == "Pending" for c in res["cases"]),
                        "quarantined": len(res.get("quarantined", []))}


def collect(run_dir, cases_path, meta_path=None, only=None):
    run = safe_path(run_dir)
    data = json.loads(safe_path(cases_path).read_text())
    validate_cases(data, require_expected=False)
    if any(not TC_ID.fullmatch(c["id"]) for c in data["cases"]):
        raise ValueError("case IDs must use TC-<feature>-<four digits>")
    # Legacy workbooks may store Expected as bullet text; enforce the same nonempty contract after normalization.
    validate_cases({**data, "cases": [{**c, "expected": expected_lines(c)} for c in data.get("cases", [])]})
    cases = {c["id"]: c for c in data["cases"] if not c.get("obsolete")}
    obsolete = {c["id"] for c in data["cases"] if c.get("obsolete")}
    excluded = set()
    if only is not None:
        # A subset run: cases outside it are ignored, not Not test. An applied stamp may list cases it made obsolete.
        wanted = list(dict.fromkeys(only))
        if not wanted:
            raise ValueError("--only: empty; name at least one case or collect without --only")
        skipped = sorted(set(wanted) & obsolete)
        if skipped:
            print(f"--only: skipping obsolete {skipped}")
        wanted = [x for x in wanted if x not in obsolete]
        unknown = sorted(set(wanted) - set(cases))
        if unknown:
            raise ValueError(f"--only: not in cases.json: {unknown}")
        if not wanted:
            raise ValueError(f"--only: nothing to collect; every case named is obsolete: {skipped}")
        excluded = set(cases) - set(wanted)
        cases = {k: v for k, v in cases.items() if k in wanted}
        only = sorted(wanted)
    histories, quarantined = {}, []
    projects = set()
    reports = []
    for f in run.glob("pw-report*.json"):  # pass order is the pass number, never the file name or mtime
        m = PASS_NAME.match(f.name)
        if not m or (m[1] and int(m[1]) < 2):
            raise ValueError(f"{f.name}: pass reports are pw-report.json (pass 1) and pw-report-pass<n>.json, n >= 2 (PW_PASS=-pass<n>); rename or remove it")
        reports.append((int(m[1] or 1), f))
    for _, f in sorted(reports):
        seen = set()
        for title, test in tests(json.loads(f.read_text())):
            match = TC_ID.match(title)
            if not match:
                continue
            tc = match[1]
            if tc in seen:
                raise ValueError(f"duplicate result ID {tc} in {f.name}; multiple projects/duplicate tests are unsupported")
            seen.add(tc)
            projects.add(test.get("projectName") or test.get("projectId") or "default")
            if len(projects) > 1:
                raise ValueError("multiple Playwright projects are unsupported; collect one configured target per run")
            if tc in excluded:
                continue
            if tc not in cases:
                quarantined.append({"id": tc, "title": title, "pass": f.name, "reason": "obsolete case" if tc in obsolete else "unknown case"})
                continue
            histories.setdefault(tc, []).append((f.name, title, test))
    previous = json.loads((run / "results.json").read_text()) if (run / "results.json").exists() else {}
    meta = json.loads(safe_path(meta_path).read_text()) if meta_path else previous.get("run_metadata", {})
    if not isinstance(meta, dict):
        raise ValueError("run metadata must be an object")
    reserved = sorted(set(meta) & set(RESERVED))
    if reserved:
        raise ValueError(f"run metadata must not set result keys: {reserved}")
    pinned = previous.get("run_metadata") if isinstance(previous.get("run_metadata"), dict) else {}
    for key in ("selection_id", "baseline_revision"):
        if key in pinned and pinned[key] != meta.get(key):
            raise ValueError(f"{key} is pinned at the first collection of this run directory; collect another selection in a new run directory")
    ev_root = run / "report" / "evidence"
    # The new tree is built beside the old one and swapped in only after every case succeeded: a malformed report never
    # leaves a partial evidence tree behind a results.json that still says OK.
    tmp_root, old_root = run / "report" / f"evidence.tmp-{os.getpid()}", run / "report" / f"evidence.old-{os.getpid()}"
    shutil.rmtree(tmp_root, ignore_errors=True)
    tmp_root.mkdir(parents=True)
    out = []
    try:
        for tc, case in cases.items():
            records, history = histories.get(tc, []), []
            dest = tmp_root / tc
            dest.mkdir()
            current = {"execution_status": "Not test", "execution_reason": "no automated test", "execution_note": "no automated test",
                       "actual": "", "expectations": [{"text": x, "status": "not asserted"} for x in expected_lines(case)]}
            title, evidence = f"{tc} {str(case.get('small', '')).strip()}".strip(), []
            for pi, (name, title, test) in enumerate(records):
                current = execution(case, title, test)
                all_evidence, attempts = [], []
                results = test.get("results", [])
                latest = pi == len(records) - 1
                for ai, attempt in enumerate(results):
                    prefix = ("" if latest else f"pass{pi + 1}-") + ("" if ai == len(results) - 1 else f"attempt{ai + 1}-")
                    try:
                        copied = save_attachments(attempt, dest, prefix)
                    except (KeyError, TypeError, ValueError, OSError) as exc:
                        raise ValueError(f"{tc}: malformed attachment in {name} ({type(exc).__name__}: {exc})") from exc
                    for e in copied:
                        if e.get("file") and not shrink(dest / e["file"]):
                            (dest / e["file"]).unlink()
                            e["file"], e["local_only"] = None, True
                        elif e.get("file"):
                            e["sha256"] = file_hash(dest / e["file"])
                    all_evidence += copied
                    attempts.append({"status": attempt.get("status"), "error": attempt.get("error"),
                                     "errors": attempt.get("errors", []), "steps": list(step_titles(attempt.get("steps")))})
                history.append({"pass": name, "title": title, "status": current["execution_status"], "reason": current["execution_reason"],
                                "expected_status": test.get("expectedStatus", "passed"), "project": test.get("projectName") or test.get("projectId") or "default",
                                "reported_status": test.get("status"), "attempts": attempts, "evidence": all_evidence})
                evidence = all_evidence
            c = {"id": tc, "title": title, **current, "status": current["execution_status"],
                 "reason": current["execution_reason"], "note": current["execution_note"], "evidence": evidence, "history": history,
                 "assumption": bool(case.get("assumption")), "pass": history[-1]["pass"] if history else None,
                 "case_snapshot": case, "case_revision": case_revision(case), "verification": {"verdict": "not_checked"}}
            c["result_revision"] = result_revision(c)
            if c["execution_status"] in SUCCESS:
                c.update(status="Pending", reason="verifier: not checked", note="verifier: not checked")
            out.append(c)
    except BaseException:
        shutil.rmtree(tmp_root, ignore_errors=True)
        raise
    # meta stays under run_metadata; the top-level copy is an alias older readers compare against it (RESERVED keys cannot be forged)
    res = {**meta, **({"only": only} if only else {}), "schema_version": 2, "run_id": previous.get("run_id") or str(uuid.uuid4()),
           "run_metadata": meta, "cases": out, "quarantined": quarantined}
    res["run_revision"] = run_revision(res)
    old = {c["id"]: c for c in previous.get("cases", [])}
    carried = 0
    for c in out:
        prior = old.get(c["id"], {})
        v = prior.get("verification", {})
        # A verdict binds the case's exact execution and evidence identity, so an unchanged case keeps it across passes.
        if (c["execution_status"] in SUCCESS and prior.get("execution_status") == c["execution_status"]
                and v.get("run_id") == res["run_id"] and v.get("case_revision") == c["case_revision"]
                and v.get("result_revision") == c["result_revision"]):
            c["verification"] = {**v, "run_revision": res["run_revision"]}
            for key in ("verified", "status", "reason", "note"):
                if key in prior:
                    c[key] = prior[key]
            carried += 1
    pv = previous.get("verifier") if isinstance(previous.get("verifier"), dict) else None
    if carried and pv:
        same = pv.get("run_revision") == res["run_revision"]  # a bumped revision resets the packet list: those files judged the old one
        res["verifier"] = {"checked": sum(c.get("verification", {}).get("verdict") in ("confirmed", "unconfirmed") for c in out),
                           "pending": sum(c["status"] == "Pending" for c in out if c["execution_status"] in SUCCESS),
                           "files": list(pv.get("files", [])) if same else [], "run_revision": res["run_revision"]}
        if not same:
            res["verifier"]["previous"] = {"run_revision": pv.get("run_revision"), "files": list(pv.get("files", []))}
        elif "previous" in pv:
            res["verifier"]["previous"] = pv["previous"]
    update_readiness(res)
    shutil.rmtree(old_root, ignore_errors=True)
    if ev_root.exists():
        ev_root.rename(old_root)
    tmp_root.rename(ev_root)
    shutil.rmtree(old_root, ignore_errors=True)  # re-collect = fresh copy; stale or duplicated files never survive
    atomic_write_json(run / "results.json", res)
    print(json.dumps({s: sum(c["status"] == s for c in out) for s in ("OK", "NG", "Flaky", "Pending", "Not test")}))
    print(f"results:  {(run / 'results.json').resolve()}")
    print(f"evidence: {ev_root.resolve()}/<TC id>/")


def merge_chunks(run_dir):
    run = safe_path(run_dir)
    parts = sorted((int(m[1]), f) for f in (run / "chunks").glob("pw-report-c*.json") if (m := CHUNK_NAME.match(f.name)))
    if not parts:
        raise ValueError(f"no chunks/pw-report-c<n>.json in {run}")
    out = run / "pw-report.json"
    if out.exists() and "dev2_chunks" not in json.loads(out.read_text()):
        raise ValueError("pw-report.json was not merged from chunks; pass 1 is never overwritten")
    merged, seen = None, {}
    for _, f in parts:
        r = json.loads(f.read_text())
        for title, _t in tests(r):
            if (m := TC_ID.match(title)) and m[1] in seen:
                raise ValueError(f"{m[1]} ran in {seen[m[1]]} and {f.name}: each case runs in exactly one chunk")
            if m:
                seen[m[1]] = f.name
        st = r.get("stats", {})
        if merged is None:
            merged = {**r, "suites": [], "errors": [], "stats": {**st, **dict.fromkeys(("expected", "unexpected", "flaky", "skipped", "duration"), 0)}}
        merged["suites"] += r.get("suites", [])
        merged["errors"] += r.get("errors", [])
        for k in ("expected", "unexpected", "flaky", "skipped", "duration"):  # duration: time Playwright ran, gaps between chunks left out
            merged["stats"][k] += st.get(k, 0)
        if st.get("startTime"):
            merged["stats"]["startTime"] = min(merged["stats"].get("startTime") or st["startTime"], st["startTime"])
    merged["dev2_chunks"] = [f.name for _, f in parts]
    atomic_write_json(out, merged)
    print(f"{len(parts)} chunks, {len(seen)} cases -> {out.resolve()}")


def verdicts(run_dir, verdicts_paths):
    """Apply schema-v2 verdict packets only to the exact run, case, execution and evidence reviewed.

    Several packets = one per verifier when the cases were split between agents. The batches are disjoint: a case judged
    differently by two packets is refused (packets are read in file-mtime order, never argument order, so no file "wins").
    Every packet must carry this run's current run_revision: after a re-run pass only the re-run cases lost their
    verification, so the pass's verifier packet names them alone. Cases no packet names keep a verdict already applied
    for this exact revision."""
    run = safe_path(run_dir)
    res = json.loads((run / "results.json").read_text())
    validate_result_integrity(res, run)
    paths = [verdicts_paths] if isinstance(verdicts_paths, (str, Path)) else list(verdicts_paths)
    if not paths:
        raise ValueError("at least one verdict packet is required")
    try:
        paths = sorted(paths, key=lambda p: safe_path(p).stat().st_mtime)
    except OSError as exc:
        raise ValueError(f"cannot read verdict packet: {exc}") from exc
    eligible = {c["id"]: c for c in res["cases"] if c["execution_status"] in SUCCESS}
    by_id, conflicts, legacy_packets = {}, [], []
    for path in paths:
        try:
            text = safe_path(path).read_text()
            data = json.loads(text[text.index("{"): text.rindex("}") + 1])
        except (OSError, ValueError) as exc:  # unreadable, no JSON object, or invalid JSON
            raise ValueError(f"{path}: not a verdict packet ({exc})") from exc
        if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
            raise ValueError(f"{path}: verdict cases must be an array")
        # A schema-1 packet (legacy flow, before revisions existed) names no run/case revision: it is applied to the
        # revision current now and marked unbound; the task engine never records an unbound verification.
        legacy = data.get("schema_version") in (None, 1) and "run_revision" not in data
        for key in () if legacy else ("schema_version", "run_id", "run_revision"):
            if data.get(key) != res.get(key):
                raise ValueError(f"{path}: verdict {key} mismatch; request verification for the current run revision")
        if legacy:
            legacy_packets.append(str(Path(path).resolve()))
        seen = set()
        for v in data["cases"]:
            if not isinstance(v, dict) or not isinstance(v.get("id"), str):
                raise ValueError(f"{path}: every verdict case must be an object with a string id")
            tc = v["id"]
            if tc in seen or tc not in eligible:
                raise ValueError(f"{path}: duplicate, unknown or non-successful verdict case: {tc}")
            seen.add(tc)
            c = eligible[tc]
            if not legacy and any(v.get(key) != c[key] for key in ("case_revision", "result_revision")):
                raise ValueError(f"{path}: {tc}: stale verdict case/result revision")
            if v.get("verdict") not in ("confirmed", "unconfirmed") or not isinstance(v.get("reason"), str):
                raise ValueError(f"{path}: {tc}: invalid verdict or reason")
            # Only evidence of the final attempt shows the passing execution; a Flaky case's failed attempt does not.
            final = [e for e in c["evidence"] if e.get("attempt") == "final" and e.get("file")]
            if v["verdict"] == "confirmed" and (not final or any(not e.get("file") for e in c["evidence"])):
                raise ValueError(f"{tc}: cannot confirm absent evidence (no final-attempt evidence file in the report)")
            judged = {"verdict": v["verdict"], "reason": v["reason"], **({"unbound": True, "schema_version": 1} if legacy else {})}
            if tc in by_id and by_id[tc][1] != judged:
                conflicts.append(f"{tc}: {by_id[tc][0]} = {by_id[tc][1]['verdict']} / {path} = {judged['verdict']}"
                                 + ("" if by_id[tc][1]["verdict"] != judged["verdict"] else " (same verdict, different reason)"))
            by_id.setdefault(tc, (path, judged))
    if conflicts:
        raise ValueError("conflicting verdicts for one case in two packets: " + "; ".join(conflicts)
                         + " — verifier batches must be disjoint; packets are ordered by file mtime, not by argument order")
    for tc, c in eligible.items():
        v = by_id.get(tc, (None, None))[1]
        if v is None:
            prior = c.get("verification", {})
            if (prior.get("verdict") in ("confirmed", "unconfirmed") and prior.get("run_id") == res["run_id"]
                    and prior.get("run_revision") == res["run_revision"] and prior.get("case_revision") == c["case_revision"]
                    and prior.get("result_revision") == c["result_revision"]):
                continue  # already judged for this exact execution; this packet does not name it
            v = {"verdict": "not_checked", "reason": "not checked"}
        c["verification"] = {**v, "run_id": res["run_id"], "run_revision": res["run_revision"],
                             "case_revision": c["case_revision"], "result_revision": c["result_revision"]}
        c["verified"] = v["verdict"]
        if v["verdict"] == "confirmed":
            c.update(status=c["execution_status"], reason=c["execution_reason"], note=c["execution_note"])
        else:
            reason = f"verifier: {v['reason']}"
            c.update(status="Pending", reason=reason, note=reason[:300])
    previous = res.get("verifier") if isinstance(res.get("verifier"), dict) else {}
    same = previous.get("run_revision") == res["run_revision"]
    files = list(previous.get("files", [])) if same else []
    files += [str(Path(p).resolve()) for p in paths if str(Path(p).resolve()) not in files]
    res["verifier"] = {"checked": sum(c["verification"].get("verdict") in ("confirmed", "unconfirmed") for c in eligible.values()),
                       "pending": sum(c["status"] == "Pending" for c in eligible.values()), "files": files, "run_revision": res["run_revision"],
                       **({"unbound": sum(bool(c["verification"].get("unbound")) for c in eligible.values())} if legacy_packets else {}),
                       **({"previous": previous["previous"]} if same and "previous" in previous else {})}
    update_readiness(res)
    atomic_write_json(run / "results.json", res)
    print(json.dumps(res["verifier"]))
    print(f"results:  {(run / 'results.json').resolve()}")


CSS = """
:root{--bg:#fff;--fg:#1d1d1f;--mut:#6e6e73;--line:#e5e5ea;--ok:#1a7f37;--ng:#cf222e;--fl:#9a6700;--nt:#6e6e73;--pd:#8250df;--link:#0969da}
@media (prefers-color-scheme:dark){:root{--bg:#111;--fg:#eee;--mut:#9a9a9f;--line:#2c2c2e;--link:#6cb6ff;--ok:#3fb950;--ng:#ff7b72;--fl:#d29922;--pd:#bc8cff}}
a{color:var(--link)}body{overflow-wrap:anywhere}table#t td:first-child{white-space:nowrap;font:12px ui-monospace,Menlo,monospace}
table#t :is(td,th):nth-child(3){white-space:nowrap}table#t td:nth-child(2){min-width:240px;width:45%}.tcw{overflow-x:auto}details pre{overflow-wrap:anywhere}.hint{color:var(--mut);font-size:12px;font-weight:400}
details.evd{margin:6px 0;padding:6px 10px}details.evd pre{max-height:420px}.evl{margin-top:8px}
.tw{overflow:auto;max-height:420px}table.db{font:12px/1.4 ui-monospace,Menlo,monospace}table.db th{position:sticky;top:0;background:var(--bg)}
body{background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,-apple-system,"Hiragino Sans",sans-serif;margin:0 auto;max-width:1100px;padding:16px}
h1{font-size:20px;margin:0 0 4px}.meta{color:var(--mut);margin-bottom:16px}
.tiles{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px}.tile{border:1px solid var(--line);border-radius:8px;padding:8px 14px;min-width:80px}
.tile b{display:block;font-size:22px}table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
.s{font-weight:600}.OK{color:var(--ok)}.NG{color:var(--ng)}.Flaky{color:var(--fl)}.Not.test,.Nottest{color:var(--nt)}.Pending{color:var(--pd)}
details{border:1px solid var(--line);border-radius:8px;margin:8px 0;padding:8px 12px}summary{cursor:pointer}
tr.crow{cursor:pointer}tr.crow:hover td,tr.crow.open td{background:color-mix(in srgb,var(--link) 7%,var(--bg))}tr.crow.open td{border-bottom:0}
table#t tr.drow>td{white-space:normal;font:inherit;padding:0 4px 14px}
.cd{border:2px solid var(--line);border-radius:8px;padding:8px 12px;scroll-margin-top:12px}.cd.focus{border-color:var(--link);box-shadow:0 0 0 3px color-mix(in srgb,var(--link) 25%,transparent)}
.cd h4:first-child{margin-top:4px}
pre{white-space:pre-wrap;background:rgba(127,127,127,.08);padding:8px;border-radius:6px;overflow:auto;max-height:320px}
video,img{max-width:100%;max-height:600px;border:1px solid var(--line);border-radius:6px}.ev{display:flex;gap:12px;flex-wrap:wrap}
table#t td:nth-child(4){min-width:84px}img.thumb{width:80px;max-width:none;height:120px;object-fit:cover;object-position:top;display:block}.vid{font-size:11px;color:var(--mut);white-space:nowrap}
dl.repro{display:grid;grid-template-columns:max-content 1fr;gap:4px 12px;margin:4px 0}dl.repro dt{color:var(--mut)}
dl.repro dd{margin:0;white-space:pre-wrap}ol.repro li{margin:2px 0}ol.repro li.NG{font-weight:600}
input{padding:6px 8px;width:100%;max-width:320px;margin-bottom:8px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg)}
.bar{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}.chips{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px}
.chip{border:1px solid var(--line);border-radius:999px;padding:4px 12px;background:var(--bg);color:var(--fg);font:inherit;cursor:pointer}
.chip[aria-pressed=true]{border-color:var(--link);background:color-mix(in srgb,var(--link) 14%,var(--bg))}.chip:disabled{opacity:.45;cursor:default}
"""

# Status chips (several = any of them) and search (every word, anywhere in id / case / note / reason / error / Expected) filter
# the table and the details together; the URL keeps the filter so a filtered link can be shared.
# Runs right after the table, so it works while the (large) details section is still loading.
FILTER_JS = """
const q=document.getElementById('q'),qn=document.getElementById('qn'),chips=[...document.querySelectorAll('.chip')],picked=new Set();
const norm=s=>s.normalize('NFKC').toLowerCase().replace(/\\s+/g,' ');
const rows=[...document.getElementById('t').tBodies[0].rows].filter(r=>r.classList.contains('crow')).map(r=>({r,id:r.dataset.case,s:r.dataset.s,text:norm(r.dataset.q||r.textContent)}));
const apply=()=>{const words=norm(q.value).split(' ').filter(Boolean);let n=0;
for(const x of rows){const show=(!picked.size||picked.has(x.s))&&words.every(w=>x.text.includes(w));x.r.hidden=!show;n+=show;
const d=x.r.nextElementSibling;if(d&&d.classList.contains('drow'))d.hidden=!show||!x.r.classList.contains('open')}
for(const c of chips)c.setAttribute('aria-pressed',c.dataset.s?picked.has(c.dataset.s):!picked.size);
qn.textContent=picked.size||words.length?(n?`${n} of ${rows.length} cases`:'No case matches'):'';
try{const u=new URL(location.href);picked.size?u.searchParams.set('status',[...picked].join(',')):u.searchParams.delete('status');
q.value.trim()?u.searchParams.set('q',q.value.trim()):u.searchParams.delete('q');history.replaceState(history.state,'',u)}catch(e){}};
const p=new URLSearchParams(location.search);for(const s of(p.get('status')||'').split(',').filter(Boolean))picked.add(s);if(p.has('q'))q.value=p.get('q');
for(const c of chips)c.onclick=()=>{const s=c.dataset.s;if(!s)picked.clear();else if(picked.has(s))picked.delete(s);else picked.add(s);apply()};
q.addEventListener('input',apply);apply();document.addEventListener('DOMContentLoaded',apply);
// a case opened by its link or the URL hash is always shown, even when the filter hides it (checked on its row: the
// details may not be parsed yet)
const reveal=d=>{if(rows.some(x=>x.id===d.id&&x.r.hidden)){picked.clear();q.value='';apply()}};
"""


def short(s, n=140):
    s = str(s or '')
    return s if len(s) <= n else s[:n].rstrip() + '…'


def esc(s):
    return html.escape(str(s or ""))


INLINE_MAX = 200 * 1024  # text evidence up to this size is embedded in the page (no download needed)


def db_table(data):
    """{"sql", "params", "rows"} snapshot -> HTML table."""
    rows = data.get("rows") or []
    if not rows:
        return f"<pre>{esc(data.get('sql'))}</pre><p>(no rows)</p>"
    cols = list(rows[0].keys())
    head = "".join(f"<th>{esc(c)}</th>" for c in cols)
    body = "".join("<tr>" + "".join(f"<td>{esc(r.get(c))}</td>" for c in cols) + "</tr>" for r in rows)
    return f"<pre>{esc(data.get('sql'))}</pre><div class=tw><table class=db><tr>{head}</tr>{body}</table></div>"


def evidence_html(tc, ev, root=None):
    media, texts, links = [], [], []
    for e in ev:
        label = f"{e['name']} ({e['attempt']})"
        if not e.get("file"):
            detail = "evidence missing" if e.get("missing") else "too large: not in the report evidence, cannot be confirmed from this report"
            links.append(f"<span>{esc(label)}: {detail}</span>"); continue
        src = f"evidence/{quote(tc)}/{quote(e['file'])}"
        path = root / "evidence" / tc / e["file"] if root else None
        if e["file"].endswith(".webm"):
            media.append(f"<div><div>{esc(label)}</div><video controls preload=none src='{src}'></video></div>")
        elif e["file"].endswith(".png"):
            media.append(f"<div><div>{esc(label)}</div><a href='{src}' target=_blank><img loading=lazy src='{src}'></a></div>")
        elif e["file"].endswith(".zip"):
            links.append(f"<a href='{src}' download>{esc(label)} ⬇</a> <span class=hint>open with <code>npx playwright show-trace</code></span>")
        elif path and path.exists() and path.stat().st_size <= INLINE_MAX:
            text = path.read_text(encoding="utf-8", errors="replace")
            content = f"<pre>{esc(text) if text else '(empty file — 0 bytes)'}</pre>"
            if e["file"].endswith(".json"):
                try:
                    data = json.loads(text)
                    content = db_table(data) if isinstance(data, dict) and "rows" in data else f"<pre>{esc(json.dumps(data, ensure_ascii=False, indent=1))}</pre>"
                except ValueError:
                    pass
            texts.append(f"<details class=evd><summary>{esc(label)} <a href='{src}' target=_blank class=hint>raw ↗</a></summary>{content}</details>")
        else:
            links.append(f"<a href='{src}' target=_blank>{esc(label)} ↗</a>")
    return (f"<div class=ev>{''.join(media)}</div>" if media else "") + "".join(texts) + (
        f"<div class=evl>{' · '.join(links)}</div>" if links else "")


def attach_files(run, files):
    """Copy files (the test case Excel with this run's results, …) into report/files/ for download from the header."""
    links = []
    if files:
        dest = run / "report" / "files"
        shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True)
        for f in map(Path, files):
            if not f.is_file():
                raise ValueError(f"--attach: no such file {f}")
            if f.stat().st_size > MAX_BYTES:
                raise ValueError(f"--attach: {f.name} is over the Pages per-file limit ({MAX_BYTES // 1024 // 1024} MB)")
            shutil.copy2(f, dest / f.name)
            links.append(f"<a href='files/{quote(f.name)}' download>{esc(f.name)} ⬇</a>")
    return f"<p class=files><b>Files:</b> {' · '.join(links)}</p>" if links else ""


def report(run_dir, trace_path=None, attach=()):
    run = Path(run_dir)
    res = json.loads((run / "results.json").read_text())
    if not isinstance(res, dict) or not isinstance(res.get("cases"), list) or any(not isinstance(c, dict) for c in res["cases"]):
        raise ValueError("malformed results.json: expected an object whose cases are objects; collect again")
    # A run collected before results schema 2 (in flight when the engine landed) is shown as it is: its verdicts are
    # unbound, not invalid. Rewriting it here would turn every verified OK into Pending just by rebuilding the page.
    legacy = res.get("schema_version") is None
    problems = {} if legacy else integrity_problems(res, run)  # only the cases an error names lose their verdict
    integrity_error = "; ".join(dict.fromkeys(problems.values()))
    if problems:
        for i, err in problems.items():
            c = res["cases"][i]
            if c.get("execution_status", c.get("status")) in SUCCESS:
                c.update(status="Pending", reason=f"integrity: {err}", note=f"integrity: {err}",
                         verified="invalidated", verification={"verdict": "invalidated", "reason": err})
        res["integrity_error"] = integrity_error
        update_readiness(res)
        atomic_write_json(run / "results.json", res)
    cases = res["cases"]
    counts = {k: sum(c["status"] == k for c in cases) for k in ("OK", "NG", "Flaky", "Pending", "Not test")}
    tiles = "".join(f"<div class=tile><span class='s {k.replace(' ', '')}'>{k}</span><b>{v}</b></div>" for k, v in counts.items())
    chips = f"<button type=button class=chip data-s=''>All <b>{len(cases)}</b></button>" + "".join(
        f"<button type=button class=chip data-s='{k}'{'' if v else ' disabled'}><span class='s {k.replace(' ', '')}'>{k}</span> <b>{v}</b></button>"
        for k, v in counts.items())
    rows = []
    for c in cases:
        cls = c["status"].replace(" ", "")
        # final-screen thumbnail in the table, so UI evidence is visible without opening each case
        files = [e["file"] for e in c["evidence"] if e.get("file")]
        pngs = [f for f in files if f.endswith(".png") and not f.startswith("attempt1-")]
        shot = next((f for f in reversed(pngs) if f.startswith("screenshot")), pngs[-1] if pngs else None)  # final screen first
        thumb = (f"<a href='#{esc(c['id'])}'><img class=thumb loading=lazy src='evidence/{quote(c['id'])}/{quote(shot)}' alt=''></a>" if shot else "") + (
            "<span class=vid>▶ video</span>" if any(f.endswith(".webm") for f in files) else "")
        # search the full note, the error and every Expected line, not only the shortened text the table shows
        find = " ".join(x for x in (c["id"], c["title"], c["status"], c.get("note"), c.get("reason"), c.get("actual"),
                                    *(e["text"] for e in c["expectations"])) if x)
        rows.append(f"<tr class=crow data-case='{esc(c['id'])}' data-s='{esc(c['status'])}' data-q='{esc(find)}'><td><a href='#{esc(c['id'])}'>{esc(c['id'])}</a></td><td>{esc(c['title'].removeprefix(c['id']).strip())}</td>"
                    f"<td class='s {cls}'>{esc(c['status'])}</td><td>{thumb}</td><td title='{esc(c.get('note'))}'>{esc(short(c.get('note')))}</td></tr>")
        exps = "".join(f"<li class='{'OK' if e['status'] == 'pass' else 'NG' if e['status'] == 'fail' else 'Nottest'}'>"
                       f"{esc(e['status'])}: {esc(e['text'])}</li>" for e in c["expectations"])
        history = ""
        if c.get("history"):
            passes = "".join(f"<li>{esc(h['pass'])}: {esc(h['status'])} — "
                             f"{esc(' → '.join(str(a.get('status', '?')) for a in h['attempts']))}"
                             f"{evidence_html(c['id'], h['evidence'], run / 'report') if hi < len(c['history']) - 1 else ''}</li>"
                             for hi, h in enumerate(c["history"]))
            history = f"<h4>Execution history</h4><ol>{passes}</ol>"
        verification = c.get("verification", {}).get("verdict", "not checked") + (" (legacy packet, not revision-bound)" if c.get("verification", {}).get("unbound") else "")
        # the case's detail is a collapsed row right under it: click the row (or open #<id>) to expand it in place
        rows.append(f"<tr class=drow hidden><td colspan=5><div class=cd id='{esc(c['id'])}'>{repro_html(c)}<h4>Expected</h4><ul>{exps or '<li>-</li>'}</ul>"
                       + f"<p>Execution: {esc(c.get('execution_status', 'legacy'))} · Verification: {esc(verification)}</p>"
                       + (f"<h4>Reason</h4><p>{esc(c['reason'])}</p>" if c.get("reason") else "")
                       + (f"<h4>Actual</h4><pre>{esc(c['actual'])}</pre>" if c.get("actual") else "")
                       + history + f"<h4>Evidence</h4>{evidence_html(c['id'], c['evidence'], run / 'report')}</div></td></tr>")
    cov = ""
    if trace_path and Path(trace_path).exists():
        items = json.loads(Path(trace_path).read_text())["items"]
        if res.get("only"):  # a subset run speaks only for the spec items its cases trace to, and only through those cases
            keep = set(res["only"])
            items = [{**i, "tc": [t for t in i["tc"] if t in keep]} for i in items if set(i.get("tc") or []) & keep]
        by_id = {c["id"]: c for c in cases}
        no_tc = [i for i in items if not i.get("tc")]
        dangling = [i for i in items if any(t not in by_id for t in i.get("tc", []))]
        covered = [i for i in items if i.get("tc") and all(t in by_id for t in i["tc"])]
        all_nt = [i for i in items if i.get("tc") and all(by_id.get(t, {}).get("status", "Not test") == "Not test" for t in i["tc"])]
        assumed = [i for i in items if i.get("assumption_only") or (
            i.get("tc") and all(by_id.get(t, {}).get("assumption") for t in i["tc"]))]
        li = lambda xs: "".join(f"<li>{esc(i['id'])} {esc(i.get('title'))}</li>" for i in xs) or "<li>none</li>"
        scope = f" (subset run: {len(res['only'])} cases)" if res.get("only") else ""
        cov = (f"<h2>Spec coverage{scope}</h2><p>{len(covered)}/{len(items)} spec items have valid test cases.</p>"
               f"<details><summary>No test case ({len(no_tc)})</summary><ul>{li(no_tc)}</ul></details>"
               f"<details><summary>Unknown case references ({len(dangling)})</summary><ul>{li(dangling)}</ul></details>"
               f"<details><summary>Covered only by assumption-based cases ({len(assumed)})</summary><ul>{li(assumed)}</ul></details>"
               f"<details><summary>All cases Not test ({len(all_nt)})</summary><ul>{li(all_nt)}</ul></details>")
    fp = run / "fix-plan.md"
    plan = f"<h2>Fix plan</h2><pre>{esc(fp.read_text(encoding='utf-8'))}</pre>" if fp.exists() else ""
    rm = res.get("run_metadata") if isinstance(res.get("run_metadata"), dict) else {}
    info = {k: rm.get(k, res.get(k)) for k in ("feature", "round", "dump_date", "commits", "run", "settings")}  # run_metadata first; top level = legacy alias
    commits = ", ".join(f"{k} {v}" for k, v in info["commits"].items()) if isinstance(info["commits"], dict) else str(info["commits"] or "")
    settings = ", ".join(map(str, info["settings"])) if isinstance(info["settings"], list) else str(info["settings"] or "")  # test-run speed options
    meta = " · ".join(x for x in (f"Round {info['round']}" if info["round"] else "", f"DB dump {info['dump_date']}" if info["dump_date"] else "",
                                  commits, info["run"] or run.name, settings) if x)
    ready = res.get("readiness", {})
    readiness = (f"<p><b>{'All cases verified OK' if ready.get('ready') and not integrity_error else 'Review required'}</b> · "
                 f"Verified: {ready.get('verified', 0)}/{len(cases)} · Pending: {counts['Pending']} · "
                 f"Quarantined: {len(res.get('quarantined', []))}</p>"
                 f"<p class=hint>Run: {esc(res.get('run_id', 'legacy'))} · Revision: {esc(res.get('run_revision', 'unbound'))}</p>")
    if integrity_error:
        readiness += f"<p class=NG>Verification invalidated: {esc(integrity_error)}</p>"
    if legacy:
        readiness += ("<p class=Pending>Results from before schema 2: verdicts are unbound (not revision-checked). "
                      "Collect again to integrity-check this run.</p>")
    if res.get("quarantined"):
        readiness += "<details><summary>Quarantined reports</summary><ul>" + "".join(
            f"<li>{esc(q['id'])}: {esc(q['reason'])} ({esc(q['pass'])})</li>" for q in res["quarantined"]) + "</ul></details>"
    notes = run / "notes.md"
    if notes.is_file():
        readiness += f"<details><summary>Script fix notes</summary><pre>{esc(notes.read_text())}</pre></details>"
    page = f"""<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>{esc(info['feature'] or 'QA')} report</title><style>{CSS}</style></head><body>
<h1>{esc(info['feature'] or 'QA run')}</h1><div class=meta>{esc(meta)}</div>{attach_files(run, attach)}{readiness}<div class=tiles>{tiles}</div>{cov}
<h2>Cases</h2><div class=bar><input id=q type=search autocomplete=off placeholder="Search id / case / note / expected"><span id=qn class=hint></span></div>
<div class=chips role=group aria-label="Filter by result">{chips}</div><div class=tcw><table id=t><thead><tr><th>ID</th><th>Case</th><th>Result</th><th>Screen</th><th>Note</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div><script>{FILTER_JS}</script>{plan}
<script>// a case expands in place under its row; only the case in focus (clicked, or the URL hash) gets the border
const show=(tr,on)=>{{tr.classList.toggle('open',on);tr.nextElementSibling.hidden=!on||tr.hidden}};
const focusCase=d=>{{for(const x of document.querySelectorAll('.cd.focus'))x.classList.remove('focus');d&&d.classList.add('focus')}};
const openCase=(id,scroll)=>{{const d=document.getElementById(id);if(!d||!d.classList.contains('cd'))return;reveal(d);
const tr=d.closest('tr').previousElementSibling;show(tr,true);focusCase(d);if(scroll)requestAnimationFrame(()=>tr.scrollIntoView({{block:'start'}}))}};
const openHash=()=>{{if(location.hash)openCase(decodeURIComponent(location.hash.slice(1)),true)}};
document.addEventListener('click',e=>{{const a=e.target.closest('a[href^="#"]');if(a){{e.preventDefault();history.pushState(null,'',a.getAttribute('href'));return openHash()}}
const tr=e.target.closest('tr.crow');if(tr&&!e.target.closest('a,video,button')){{const on=!tr.classList.contains('open');show(tr,on);
if(on)focusCase(tr.nextElementSibling.querySelector('.cd'))}}}});
addEventListener('popstate',openHash);openHash()</script>
</body></html>"""
    (run / "report").mkdir(exist_ok=True)
    (run / "report" / "index.html").write_text(page, encoding="utf-8")
    print(f"report:   {(run / 'report' / 'index.html').resolve()}")


DB_SNAPSHOT = re.compile(r"^db-(before|after)\b")


def row_diff(before, after):
    """Rows as a multiset: added / removed, and a removed + added row sharing the first column's value as changed."""
    key = lambda r: json.dumps(r, sort_keys=True, ensure_ascii=False)
    left = {}
    for r in before:
        left.setdefault(key(r), []).append(r)
    added, unchanged = [], 0
    for r in after:
        if left.get(key(r)):
            left[key(r)].pop(); unchanged += 1
        else:
            added.append(r)
    removed = [r for rs in left.values() for r in rs]
    first = lambda r: (next(iter(r)), json.dumps(next(iter(r.values())), ensure_ascii=False)) if isinstance(r, dict) and r else None
    changed = []
    for r in list(removed):
        k = first(r)
        match = next((a for a in added if k is not None and first(a) == k and set(a) == set(r)), None)
        if match is not None:
            removed.remove(r); added.remove(match)
            changed.append({"key": {k[0]: r[k[0]]}, "before": {f: r[f] for f in r if r[f] != match[f]},
                            "after": {f: match[f] for f in r if r[f] != match[f]}})
    return {"added": added, "removed": removed, "changed": changed, "unchanged": unchanged}


def db_diff(run_dir):
    """<run>/db-diff/<TC id>.json for every OK/Flaky case: the final attempt's db-before*/db-after* snapshots paired by
    identical sql + params, reduced to the rows that differ. Derived, never evidence: the verifier reads it first and opens
    the full snapshot (named in it, with its sha256) when the diff cannot decide."""
    run = safe_path(run_dir)
    res = json.loads((run / "results.json").read_text())
    root, out_dir = run / "report" / "evidence", run / "db-diff"
    written = 0
    for c in res["cases"]:
        if c.get("execution_status") not in SUCCESS:
            continue
        snaps = {"before": [], "after": []}
        for e in c.get("evidence", []):
            if e.get("attempt") != "final" or not e.get("file") or not (m := DB_SNAPSHOT.match(e.get("name", ""))):
                continue
            path = safe_path(root / c["id"] / e["file"])
            if not path.is_file() or file_hash(path) != e.get("sha256"):
                raise ValueError(f"{c['id']}: evidence missing or changed; collect again")
            data = json.loads(path.read_text())
            snaps[m[1]].append({"file": e["file"], "sha256": e["sha256"], "sql": data.get("sql"),
                                "params": data.get("params"), "rows": data.get("rows") or []})
        if not snaps["before"] and not snaps["after"]:
            continue
        tables, after = [], list(snaps["after"])
        for b in snaps["before"]:
            a = next((x for x in after if (x["sql"], x["params"]) == (b["sql"], b["params"])), None)
            if a is None:
                continue
            after.remove(a)
            tables.append({"sql": b["sql"], "params": b["params"],
                           "before": {"file": b["file"], "sha256": b["sha256"], "rows": len(b["rows"])},
                           "after": {"file": a["file"], "sha256": a["sha256"], "rows": len(a["rows"])},
                           **row_diff(b["rows"], a["rows"])})
        paired = {t[s]["file"] for t in tables for s in ("before", "after")}
        unpaired = [{"file": s["file"], "sha256": s["sha256"], "sql": s["sql"], "rows": len(s["rows"])}
                    for s in snaps["before"] + snaps["after"] if s["file"] not in paired]
        atomic_write_json(out_dir / f"{c['id']}.json", {
            "id": c["id"], "run_revision": res.get("run_revision"), "result_revision": c.get("result_revision"),
            "note": "derived from the evidence files named here; a row's state that did not change is only in the full snapshot",
            "tables": tables, "unpaired": unpaired})
        written += 1
    print(f"{written} cases -> {out_dir.resolve()}/<TC id>.json")
    return written


def main(argv=None):
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect"); c.add_argument("run_dir"); c.add_argument("cases"); c.add_argument("--meta")
    c.add_argument("--only", help="comma-separated TC ids: a subset run")
    r = sub.add_parser("report"); r.add_argument("run_dir"); r.add_argument("--trace")
    r.add_argument("--attach", nargs="*", default=[], help="files offered for download in the report header (e.g. the test case Excel)")
    v = sub.add_parser("verdicts"); v.add_argument("run_dir"); v.add_argument("verdicts", nargs="+")
    ch = sub.add_parser("chunks"); ch.add_argument("run_dir")
    dd = sub.add_parser("dbdiff"); dd.add_argument("run_dir")
    a = p.parse_args(argv)
    if a.cmd == "collect":  # --only given but blank ("", " , ") is an error in collect, never a silent full run
        collect(a.run_dir, a.cases, a.meta, [x.strip() for x in a.only.split(",") if x.strip()] if a.only is not None else None)
    elif a.cmd == "report":
        report(a.run_dir, a.trace, a.attach)
    elif a.cmd == "chunks":
        merge_chunks(a.run_dir)
    elif a.cmd == "dbdiff":
        db_diff(a.run_dir)
    else:
        verdicts(a.run_dir, a.verdicts)


if __name__ == "__main__":
    main()
