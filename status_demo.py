"""Two real jobs on a single disposable HTCondor slot. No live config is read."""
import json
from pathlib import Path
import subprocess
import sys
import time

# In isolated mode only add the verified temporary directory and its package.
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "pool"))
from htcondor_agent import submit
from sandbox.agent import require
from sandbox.codex_demo import running_pool
import pool_status


def launch(mcp, label):
    spec = submit.render(pool="lab", worker="desktop", cpus=1, memory=128, disk=8)
    receipt = mcp("submit_job", submit_file=spec)
    require(receipt["proc_count"] == 1 and receipt["needs_upload"], "Unexpected submission")
    job = f"{receipt['cluster_id']}.0"
    # Hold the CPU until the snapshot is recorded, even on a slow Docker host.
    script = f"""#!/bin/bash
set -eu
for i in {{1..150}}; do
    if test -f /tmp/home/{label}.finish; then
        echo {label}-complete
        exit 0
    fi
    sleep 1
done
exit 1
"""
    staged = mcp("upload_job_input", job_id=job, files=[dict(filename="run.sh", data=script)])
    require(staged["released"] is True, "Job was not released")
    return job


def wait_for(mcp, job, event):
    cluster, proc = job.split(".")
    watch = mcp("watch_jobs", constraint=f"ClusterId == {cluster} && ProcId == {proc}",
                event=event, mode="all", ttl_seconds=300)
    identity = watch["watch_id"]
    deadline = time.monotonic() + 75
    while not watch.get("fired"):
        require(time.monotonic() < deadline, f"Timed out waiting for {job} to reach {event}")
        rows = mcp("check_watches", watch_id=identity, include_delivered=True,
                   wait_seconds=10)["watches"]
        watch = next((row for row in rows if row["watch_id"] == identity), None)
        require(watch is not None, f"Watch for {job} disappeared")
    require(not watch.get("unsatisfiable"), f"Job {job} did not reach {event}")


def finish(name, mcp, job, label):
    subprocess.run(["docker", "exec", name, "touch", f"/tmp/home/{label}.finish"],
                   timeout=10, check=True)
    wait_for(mcp, job, "done")
    ad = pool_status.snapshot(mcp, job)["jobs"][0]
    require(ad["state"] == "completed" and ad.get("exit_code") == 0
            and ad.get("by_signal") is False, f"Unexpected exit for {job}")
    files = {row["filename"]: row for row in mcp("get_job_output", job_id=job)["files"]}
    for suffix, expected in (("out", f"{label}-complete\n"), ("err", "")):
        item = files[f"cpu-{job}.{suffix}"]
        require(not item.get("is_truncated") and not item.get("is_base64")
                and item["size"] == len(expected) and item.get("data", "") == expected,
                f"Unexpected {suffix} for {job}")
    return dict(id=job, exit_code=0, output_verified=True)


def observe(mcp, running, waiting=None):
    # The collector can receive the slot update after the scheduler's running event.
    deadline = time.monotonic() + 20
    while True:
        report = pool_status.snapshot(mcp)
        jobs = {row["id"]: row for row in report["jobs"]}
        require(len(report["machines"]) == 1, "Expected one machine")
        if (jobs.get(running, {}).get("state") == "running" and jobs[running].get("host")
                and report["machines"][0]["idle_cpus"] == 0
                and (not waiting or (jobs.get(waiting, {}).get("state") == "waiting"
                                     and "cpu" in jobs[waiting]["observations"]))):
            return report
        require(time.monotonic() < deadline, "Pool did not report the expected one-CPU contention")
        time.sleep(1)


def run(as_json):
    snapshots, results = [], []

    def show(title, report):
        snapshots.append(report)
        if not as_json:
            print(f"\n{title}\n{pool_status.format_report(report)}")

    with running_pool() as (name, mcp):
        first = launch(mcp, "first")
        wait_for(mcp, first, "running")
        second = launch(mcp, "second")
        show("1  Two jobs, one CPU", observe(mcp, first, second))
        results.append(finish(name, mcp, first, "first"))
        wait_for(mcp, second, "running")
        show(f"2  {first} finished and released the CPU", observe(mcp, second))
        results.append(finish(name, mcp, second, "second"))
    if as_json:
        print(json.dumps(dict(verified=True, snapshots=snapshots, results=results)))
    else:
        print("\nPASS  Both jobs exited 0. Verified stdout and stderr. The pool has stopped.")


if __name__ == "__main__":
    try:
        run("--json" in sys.argv[1:])
    except (RuntimeError, OSError, EOFError, KeyError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"Status demo failed: {exc or 'MCP disconnected'}")
