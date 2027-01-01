"""Run only inside the isolated HTCondor image, with generated profiles on stdin."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from classad2 import ClassAd, ExprTree


def attribute(name):
    return subprocess.check_output(["condor_config_val", "-subsystem", "STARTD", name],
                                   text=True).strip()


def check(config, site):
    path = Path("/tmp/agent-rules.cfg")
    path.write_text(f"""START = {site}
WANT_SUSPEND = False
WANT_VACATE = True
SUSPEND = False
PREEMPT = False
CONTINUE = True
STARTD_ATTRS = Cpus
""" + config["files"]["startd.cfg"])
    os.environ["CONDOR_CONFIG"] = str(path)
    attrs = attribute("STARTD_ATTRS")
    for key in ("Cpus", "AgentWorker", "AgentPool", "AgentPreset", "AgentGPUMode", "AgentMaxJobCpus"):
        assert key in attrs, key
    now = int(time.time())
    idle = dict(AgentDesktopBusy=False, AgentDesktopKnown=True, AgentDesktopChecked=now,
                AgentGPUChecked=now, AgentBatchLimitMiB=4096)
    cpu = dict(AgentPoolJob=True, RequestCpus=1, RequestGPUs=0)
    gpu = dict(cpu, RequestGPUs=1, AgentPeakVRAMMiB=2048)
    start = ExprTree(attribute("START"))

    def allowed(job, machine=idle):
        return start.eval(ClassAd(machine), ClassAd(job)) is True

    assert allowed(dict(AgentPoolJob=False, RequestCpus=99, RequestGPUs=5), {}) == (site != "False")
    assert allowed(cpu) == (site != "False")
    if site == "False":
        assert not allowed(gpu)
        return
    shared = attribute("AgentGPUMode") == '"shared"'
    assert allowed(gpu) == (shared or config["preset"] == "batch")
    assert not allowed(dict(cpu, RequestCpus=64))
    if "worker.toml" in config["files"]:
        assert not allowed(cpu, {})
        assert not allowed(cpu, dict(idle, AgentDesktopChecked=now-25))
        busy = ClassAd(dict(idle, AgentDesktopBusy=True))
        assert not allowed(cpu, dict(idle, AgentDesktopBusy=True))
        for name in ("SUSPEND", "PREEMPT"):
            rule = ExprTree(attribute(name))
            assert rule.eval(busy, ClassAd(cpu)) == (name == "SUSPEND")
            assert rule.eval(busy, ClassAd(dict(cpu, AgentRestartable=True))) == (name == "PREEMPT")
    if shared:
        for blocked in (dict(idle, AgentGPUChecked=now-31), dict(idle, AgentBatchLimitMiB=0),
                        dict(idle, AgentBatchLimitMiB=1024)):
            assert not allowed(gpu, blocked)
            assert allowed(cpu, blocked)


if __name__ == "__main__":
    for plan in json.load(sys.stdin):
        for baseline in ("False", "True || False"):
            check(plan, baseline)
