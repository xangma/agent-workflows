"""Replay the public worktree fixture's actual Git history on a disposable pool.

Invoked by setup.py from a temporary directory beside both verified packages.
Only fixed test inputs from the fixture can be submitted.
"""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import uuid


ROOT = Path(__file__).resolve().parent
KIT = ROOT / "worktrees"
ADA = ROOT / "shipping" / "ada"
sys.path[:0] = [str(ROOT / "pool"), str(ROOT)]
from htcondor_agent import inbox, submit
from sandbox import codex_demo as pool
from sandbox.agent import require


FILES = ("shipping.py", "test_shipping.py")
RUN = """#!/bin/bash
set -eu
exec /usr/bin/env -i /opt/python/bin/python3 -IBS - <<'PY'
import hashlib, io, json, pathlib, sys, unittest
sys.path.insert(0, ".")
suite = unittest.defaultTestLoader.loadTestsFromName("test_shipping")
result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
print(json.dumps(dict(tests=result.testsRun, errors=len(result.errors),
    failed=len(result.failures), digests=[hashlib.sha256(pathlib.Path(name).read_bytes()).hexdigest()
    for name in ("shipping.py", "test_shipping.py")])))
sys.exit(int(not result.wasSuccessful()))
PY
"""


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ADA)


def preview(source, target, previous=None, expected="clean"):
    cmd = [sys.executable, "-IB", str(KIT / "handoff/agent_handoff.py"), source, target]
    if previous:
        cmd += ["--expect", *(previous[k] for k in ("source", "target", "tree"))]
    result = subprocess.run(cmd, cwd=ADA, capture_output=True, text=True, timeout=20)
    require(result.returncode == {"clean": 0, "conflict": 1, "stale": 3}[expected],
            result.stderr or result.stdout)
    report = json.loads(result.stdout)
    require(report["status"] == expected, "Unexpected merge preview")
    return report


def check_output(mcp, cluster, digests, failed):
    job = f"{cluster}.0"
    ads = mcp("query_jobs", constraint=f"ClusterId == {cluster}", limit=2,
              projection=["ClusterId", "ProcId", "JobStatus", "ExitBySignal",
                          "ExitCode", "LastRemoteHost"])["jobs"]
    require(len(ads) == 1 and ads[0]["ClusterId"] == cluster and ads[0]["ProcId"] == 0
            and ads[0]["JobStatus"] == 4 and ads[0]["ExitBySignal"] is False
            and ads[0]["ExitCode"] == int(bool(failed)) and ads[0]["LastRemoteHost"],
            "Missing or unexpected worker exit status")
    result = mcp("get_job_output", job_id=job)
    files = {f["filename"]: f for f in result["files"]}
    require(result["job_id"] == job and len(files) == len(result["files"]), "Wrong test job")
    for ext in ("err", "out"):
        item = files[f"cpu-{job}.{ext}"]
        data = item.get("data", "")
        require(not item.get("is_truncated") and not item.get("is_base64")
                and len(data.encode()) == item["size"], "Incomplete worker output")
        if ext == "err":
            require(not data, "Unexpected worker stderr")
        else:
            require(json.loads(data) == dict(tests=2, errors=0, failed=failed, digests=digests),
                    "Worker ran the wrong files or returned unexpected test results")


def test_tree(mcp, session, candidate, failed):
    blobs = [git("cat-file", "blob", f"{candidate['tree']}:{name}") for name in FILES]
    digests = [hashlib.sha256(blob).hexdigest() for blob in blobs]
    spec = submit.render(pool="lab", worker="desktop", cpus=1, memory=128, disk=16,
                         inputs=FILES, completion="resume")
    result = mcp("submit_job", submit_file=spec)
    cluster = result["cluster_id"]
    job = f"{cluster}.0"
    require(result.get("job_id", job) == job, "Unexpected process ID")
    result["job_id"] = job
    saved = pool.register(ROOT, ADA, mcp, session, result, spec)
    print(f"  Submitted {job} for tree {candidate['tree'][:12]}. Saved the completion watch.")
    files = [dict(filename="run.sh", data=RUN)]
    files += [dict(filename=k, data=v.decode()) for k, v in zip(FILES, blobs)]
    uploaded = mcp("upload_job_input", job_id=job, files=files)
    require(uploaded["released"] and uploaded["file_count"] == 3, "Upload failed")
    with closing(inbox.connect(ROOT)) as db:
        outcome = pool.wait_for_job(db, mcp, saved, session, cluster)
        require(outcome == ("failed" if failed else "exit 0"), f"Unexpected outcome {outcome}")
        pool.claim_session(db, session, ADA, cluster)
        check_output(mcp, cluster, digests, failed)
        pool.acknowledge(db, cluster)
    print(f"  Verified {job} and both input hashes. {2-failed} passed, {failed} failed.")
    return cluster


def run():
    start = time.monotonic()
    times = []

    def step(message):
        times.append(round(time.monotonic() - start, 4))
        print(f"{len(times)}. {message}")

    step("Run Agent Coordination and Agent Handoff in disposable Git worktrees.")
    subprocess.run([sys.executable, "-IB", str(KIT / "demo.py"), "--keep", str(ADA.parent)],
                   check=True, stdout=subprocess.DEVNULL)
    step("Both agents spotted shipping.py. Replay their commits on a real HTCondor worker.")
    session = str(uuid.uuid4())
    with pool.running_pool() as (_, mcp):
        baseline = preview("main", "main")
        red = test_tree(mcp, session, baseline, 2)
        step("Two expected failures on main. Try Ada's threshold and Ben's express fee.")
        # The public demo's merge parents retain both sides of the review.
        git("branch", "review", "HEAD^2~2")
        first = preview("review", "HEAD^1")
        green = test_tree(mcp, session, first, 0)
        step("Both tests passed on the first candidate. Ben proposes another threshold.")
        git("update-ref", "refs/heads/review", "HEAD^2~1", first["source"])
        conflict = preview("review", "HEAD^1", first, "conflict")
        require(conflict["conflicts"] == ["shipping.py"], "Expected a conflicting threshold")
        step("Conflict in shipping.py. Skip submission and advance to Ben's resolution.")
        git("update-ref", "refs/heads/review", "HEAD^2", conflict["source"])
        stale = preview("review", "HEAD^1", first, "stale")
        require(stale["tree"] == first["tree"] and stale["source"] != first["source"],
                "Expected a new commit with the same files")
        step("The files match but the source commit changed. Reject the old result and retest.")
        final = preview("review", "HEAD^1")
        retest = test_tree(mcp, session, final, 0)
        preview("review", "HEAD^1", final)
        require(git("rev-parse", "HEAD^{tree}").decode().strip() == final["tree"],
                "The fixture's merged tree differs from what passed")
    step("PASS  The source, target and tested tree match. The pool stopped.")
    return times, [red, green, retest]


if __name__ == "__main__":
    try:
        times, jobs = run()
        if len(sys.argv) == 2:
            from replay import save
            save(Path(sys.argv[1]), times, jobs)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(f"Pipeline failed: {exc}")
