"""Read-only HTCondor snapshots. Only request and return bounded, selected fields."""
from contextlib import closing
from datetime import datetime, timezone
import json
import re
import time


SLOT = ("Name", "Machine", "State", "Activity", "DynamicSlot", "SlotType",
        "Cpus", "Memory", "GPUs", "TotalSlotCpus", "AgentPreset", "AgentGPUMode", "AgentMaxJobCpus")
JOB = ("ClusterId", "ProcId", "JobStatus", "RemoteHost", "RequestCpus", "RequestMemory",
       "RequestGPUs", "HoldReasonCode", "ExitCode", "ExitBySignal", "AgentPoolJob")
POLICY = ("AgentDesktopReason", "AgentDesktopChecked", "AgentDesktopKnown", "AgentDesktopBusy",
          "AgentInference", "AgentGPUChecked", "AgentBatchLimitMiB")
OPTIONAL = ("GameKnown", "GameActive", "GameChecked", "GameUntil", "InferenceKnown",
            "InferenceChecked", "InferenceInFlight", "InferenceQueued", "InferenceLeases")
PEAK = "AgentPeakVRAMMiB"
STATES = {1: "waiting", 2: "running", 3: "removed", 4: "completed", 5: "held",
          6: "transferring", 7: "suspended"}
LIMIT = 200
MAX_ANALYSES = 5


def attributes(path):
    """Optional site names for published ClassAds. Never accept expressions."""
    import tomllib
    if not path.exists():
        return {}
    with path.open("rb") as stream:
        data = tomllib.load(stream)
    names = data.get("attributes")
    if (set(data) != {"attributes"} or not isinstance(names, dict)
            or not names.keys() <= set((*POLICY, *OPTIONAL, PEAK))
            or not all(isinstance(v, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", v)
                       for v in names.values())):
        raise ValueError("Invalid status attribute mapping")
    return names


def number(value):
    return value if type(value) is int and value >= 0 else None


def label(value):
    # Avoid printing expressions, control sequences or arbitrary messages from ads.
    if isinstance(value, str) and re.fullmatch(r"[-A-Za-z0-9_@.+:]{1,255}", value):
        return value


def fresh(ad, key, now, age):
    checked = number(ad.get(key))
    return checked is not None and 0 <= now - checked < age


def policy(ad, now):
    info = {}
    if ad.get("AgentPreset") in ("gaming", "inference", "batch"):
        info["preset"] = ad["AgentPreset"]
    if ad.get("AgentGPUMode") in ("reserved", "dedicated", "shared"):
        info["gpu_mode"] = ad["AgentGPUMode"]
    if number(ad.get("AgentMaxJobCpus")):
        info["max_job_cpus"] = ad["AgentMaxJobCpus"]
    if any(k in ad for k in POLICY[:4]):
        reason = ad.get("AgentDesktopReason")
        if (ad.get("AgentDesktopKnown") is not True or not fresh(ad, "AgentDesktopChecked", now, 20)
                or reason not in ("gaming", "interactive", "cooldown", "idle")
                or (reason == "idle" and ad.get("AgentDesktopBusy") is True)):
            reason = "unknown"
        info["desktop"] = reason
    elif "GameKnown" in ad:
        if (ad["GameKnown"] is not True or not fresh(ad, "GameChecked", now, 20)
                or type(ad.get("GameActive")) is not bool or number(ad.get("GameUntil")) is None):
            info["desktop"] = "unknown"
        elif ad["GameActive"]:
            info["desktop"] = "gaming"
        elif ad["GameUntil"] > now:
            info["desktop"] = "cooldown"
        else:
            info["gaming"] = False
    if "InferenceKnown" in ad:
        counts = [number(ad.get(k)) for k in ("InferenceInFlight", "InferenceQueued", "InferenceLeases")]
        if ad["InferenceKnown"] is not True or not fresh(ad, "InferenceChecked", now, 30) or None in counts:
            info["inference"] = "unknown"
        else:
            info["inference"] = next((s for n, s in zip(counts, ("active", "queued", "reserved")) if n),
                                     "idle")
    if ("AgentInference" in ad or "AgentGPUChecked" in ad
            or ("AgentBatchLimitMiB" in ad and ad.get("GPUs") != 0)):
        valid = fresh(ad, "AgentGPUChecked", now, 30) and info.get("inference") != "unknown"
        info["batch_mib"] = number(ad.get("AgentBatchLimitMiB")) if valid else None
        action = ad.get("AgentInference")
        if action in ("wait", "admit", "share", "checkpoint", "unavailable"):
            info["inference_plan"] = action if valid else "unknown"
    return info


def idle_amount(slot, key):
    if slot["idle"] is None:
        return None
    return slot[key] if slot["idle"] else 0


def machines(ads, now):
    groups = {}
    for ad in ads:
        name, host = label(ad.get("Name")), label(ad.get("Machine"))
        if not name or not host:
            raise ValueError("Invalid machine identity")
        dynamic = ad.get("DynamicSlot") is True or ad.get("SlotType") == "Dynamic"
        state, activity = label(ad.get("State")), label(ad.get("Activity"))
        idle = not dynamic and state == "Unclaimed" and activity == "Idle"
        if not state or not activity:
            idle = None
        cpus = number(ad.get("Cpus"))
        slot = dict(name=name, dynamic=dynamic, state=state, activity=activity, idle=idle,
                    cpus=cpus, memory_mib=number(ad.get("Memory")), gpus=number(ad.get("GPUs")))
        if not dynamic:
            slot.update(total_cpus=number(ad.get("TotalSlotCpus")), **policy(ad, now))
        groups.setdefault(host, []).append(slot)
    result = []
    for host, slots in sorted(groups.items()):
        # A dynamic child is already included in its parent's total capacity.
        parents = [s for s in slots if not s["dynamic"]]
        free = [idle_amount(s, "cpus") for s in parents]
        total = [s["total_cpus"] for s in parents]
        result.append(dict(name=host, idle_cpus=sum(free) if parents and None not in free else None,
                           total_cpus=sum(total) if parents and None not in total else None,
                           slots=sorted(slots, key=lambda s: s["name"])))
    return result


def match(mcp, job):
    """Keep scheduler counts separate from any observed resource limits."""
    try:
        result = mcp("analyze_job_match", job_id=job)["result"]
        total, matches = number(result["total_slots"]), number(result["full_matches"])
        if total is None or matches is None or matches > total:
            return None
        report = dict(matched=matches, total=total)
        # Never output raw expressions. Only use an unambiguous placement
        # comparison to scope observations, not arbitrary resource tests.
        for rule in result.get("predicates", []):
            if not re.fullmatch(r'\(?\s*TARGET\.(?:OpSys|Arch|Machine|Name|\w*Worker|\w*Host)'
                                r'\s*=\??=\s*"[-\w.@+]+"\s*\)?', rule.get("source", ""), re.I):
                continue
            sample = rule.get("sample_matched_hosts", [])
            if matches <= 1 and rule.get("matched") == 1 and len(sample) == 1 and label(sample[0]):
                report["candidate"] = sample[0]
            if rule.get("matched") == 0 and total:
                report["placement_mismatch"] = True
        return report
    except (RuntimeError, KeyError, TypeError, AttributeError, IndexError):
        return None


def observations(slots, request, analysis, agent_job):
    """Describe current slot ads independently of the requirements evaluation."""
    clues = {}
    candidate = (analysis or {}).get("candidate")
    possible = [s for s in slots if not s["dynamic"] and (not candidate or s["name"] == candidate)]
    if not possible:
        return clues
    for key, unit in (("cpus", "CPU"), ("memory_mib", "MiB of RAM"), ("gpus", "GPU unit")):
        need = request.get(key)
        values = [idle_amount(s, key) for s in possible]
        if need and None not in values and max(values) < need:
            tag = "cpu" if key == "cpus" else key
            best = max(values)
            if best == 0:
                clues[tag] = {"cpus": "no idle CPUs", "memory_mib": "no idle RAM",
                              "gpus": "no idle GPU units"}[key]
            else:
                clues[tag] = f"at most {best} {unit} idle per slot, need {need}"
            break
    if agent_job:
        limits = [s.get("max_job_cpus") for s in possible]
        if request.get("cpus") and all(limits) and max(limits) < request["cpus"]:
            clues["cpu_limit"] = f"per-job CPU limit {max(limits)}, need {request['cpus']}"
        if request.get("gpus") and all(s.get("gpu_mode") == "reserved" for s in possible):
            clues["gpu_policy"] = "GPUs reserved from batch work"
    if len(possible) == 1:
        slot = possible[0]
        desktop = slot.get("desktop")
        if desktop and desktop != "idle":
            clues["desktop"] = f"desktop {desktop}"
        if request.get("gpus") or request.get("peak_mib"):
            activity = slot.get("inference")
            if activity and activity != "idle":
                clues["inference"] = f"inference {activity}"
            peak = request.get("peak_mib")
            limit = slot.get("batch_mib")
            if "batch_mib" in slot and limit is None:
                clues["vram"] = "no fresh batch VRAM limit"
            elif limit is not None and peak and limit < peak:
                clues["vram"] = f"batch VRAM limit {limit} MiB, need {peak} MiB"
    return clues


def describe(ad, slots, mcp, analysis_enabled):
    if any(number(ad.get(k)) is None for k in ("ClusterId", "ProcId", "JobStatus")):
        raise ValueError("Invalid job record")
    job = f"{ad['ClusterId']}.{ad['ProcId']}"
    state = STATES.get(ad["JobStatus"], "unknown")
    request = dict(cpus=number(ad.get("RequestCpus")), memory_mib=number(ad.get("RequestMemory")),
                   gpus=number(ad.get("RequestGPUs")), peak_mib=number(ad.get(PEAK)))
    row = dict(id=job, state=state, request=request)
    if state == "waiting":
        analysis = match(mcp, job) if analysis_enabled is True else None
        clues = observations(slots, request, analysis, ad.get("AgentPoolJob") is True)
        row.update(match=analysis, observations=clues)
        if analysis:
            why = f"job requirements match {analysis['matched']}/{analysis['total']} slot ads"
            if analysis.get("placement_mismatch"):
                why += ". No slot matches a placement constraint"
        elif analysis_enabled is None:
            why = f"run agent-workflows explain {job} for match details"
        else:
            why = "match analysis unavailable"
        if clues:
            candidate = (analysis or {}).get("candidate")
            where = " on " + candidate if candidate else ""
            why += f". Current readings{where} show " + ", ".join(clues.values())
        elif not slots:
            why += ". No machines advertised"
        elif analysis and analysis["matched"] > 0:
            why += ". Dispatch still pending, no specific blocker confirmed"
    elif state == "running":
        row["host"] = label(ad.get("RemoteHost"))
        why = ("assigned to " + row["host"]) if row["host"] else "scheduler reports running, host unknown"
    elif state == "held":
        code = number(ad.get("HoldReasonCode"))
        row["hold_code"] = code
        why = f"hold code {code}, check the scheduler hold reason" if code is not None else "scheduler hold"
    elif state == "completed":
        code = number(ad.get("ExitCode"))
        signal = ad.get("ExitBySignal")
        row.update(exit_code=code, by_signal=signal if type(signal) is bool else None)
        why = ("terminated by signal" if signal is True else f"exit {code}"
               if signal is False and code is not None else "exit unverified")
    else:
        why = {"suspended": "execution paused", "transferring": "transferring output",
               "removed": "removed from queue"}.get(state, "unknown scheduler state")
    row["why"] = why
    return row


def query(mcp, tool, field, columns, names, **options):
    mapping = {k: names.get(k, k) for k in columns}
    reply = mcp(tool, projection=list(dict.fromkeys(mapping.values())), limit=LIMIT, **options)
    rows = reply[field]
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Invalid scheduler response")
    more = reply.get("has_more", len(rows) >= LIMIT)
    return [{k: row[v] for k, v in mapping.items() if v in row} for row in rows], bool(more)


def snapshot(mcp, job=None, names=None):
    if job is not None and not re.fullmatch(r"[0-9]{1,10}\.[0-9]{1,10}", job):
        raise ValueError("Expected a job ID such as 42.0")
    constraint = "JobStatus != 3 && JobStatus != 4"
    if job:
        cluster, proc = map(int, job.split("."))
        constraint = f"ClusterId == {cluster} && ProcId == {proc}"
    names = names or {}
    tools = mcp.tools()
    if not {"query_pool", "query_jobs"} <= tools:
        raise ValueError("The MCP server must offer query_pool and query_jobs")
    columns = (*SLOT, *POLICY, *(key for key in OPTIONAL if key in names))
    ads, more_slots = query(mcp, "query_pool", "ads", columns, names, mode="list")
    rows, more_jobs = query(mcp, "query_jobs", "jobs", (*JOB, PEAK), names, constraint=constraint)
    if job and (len(rows) != 1 or rows[0].get("ClusterId") != cluster or rows[0].get("ProcId") != proc):
        raise ValueError(f"Job {job} was not found in the current queue")
    now = time.time()
    hosts = machines(ads, now)
    slots = [s for host in hosts for s in host["slots"]]
    jobs = []
    remaining = MAX_ANALYSES
    for ad in rows:
        enabled = ("analyze_job_match" in tools) if remaining > 0 else None
        row = describe(ad, slots, mcp, enabled)
        if row["state"] == "waiting":
            remaining -= 1
        jobs.append(row)
    # Match actual scheduler assignments by full slot name, including dynamic children.
    assigned = {row["host"]: row["id"] for row in jobs if row.get("host")}
    for slot in slots:
        if slot["name"] in assigned:
            slot["job"] = assigned[slot["name"]]
    return dict(observed_at=datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds"),
                machines=hosts, jobs=jobs, more_slots=more_slots, more_jobs=more_jobs)


def resource_list(row):
    parts = []
    for key, unit in (("cpus", "CPU"), ("memory_mib", "MiB RAM"), ("gpus", "GPU unit"),
                      ("peak_mib", "MiB VRAM")):
        value = row.get(key)
        if value or (key == "cpus" and value == 0):
            suffix = "s" if key in ("cpus", "gpus") and value != 1 else ""
            parts.append(f"{value} {unit}{suffix}")
    return ", ".join(parts)


def format_report(report):
    hosts, jobs = report["machines"], report["jobs"]
    lines = [f"Machines ({len(hosts)})  {report['observed_at']}"]
    for host in hosts:
        free, total = (host[k] if host[k] is not None else "?" for k in ("idle_cpus", "total_cpus"))
        lines.append(f"  {host['name']}  {free}/{total} CPUs idle")
        for slot in host["slots"]:
            activity = slot["activity"] or "unknown"
            if slot["idle"] and slot["cpus"] == 0:
                activity = "All CPUs allocated"
            elif slot["state"] and slot["state"] not in ("Claimed", "Unclaimed"):
                activity = slot["state"] + "/" + activity
            if slot.get("job"):
                activity += " with job " + slot["job"]
            details = [activity, resource_list(slot)]
            if "preset" in slot:
                details.append(slot["preset"] + " preset")
            if "gpu_mode" in slot:
                details.append("GPU " + slot["gpu_mode"])
            if "max_job_cpus" in slot:
                details.append(f"CPU limit {slot['max_job_cpus']}/job")
            if slot.get("gaming") is False:
                details.append("no game detected")
            for key, title in (("desktop", "desktop"), ("inference", "inference"),
                               ("inference_plan", "inference plan")):
                if key in slot:
                    details.append(f"{title} {slot[key]}")
            if "batch_mib" in slot:
                limit = slot["batch_mib"]
                details.append(f"batch limit {limit} MiB" if limit is not None else "batch limit unknown")
            lines.append(f"    {slot['name']}  " + " | ".join(filter(None, details)))
    if report["more_slots"]:
        lines.append("  More slots exist. Machine totals and observations are partial.")
    lines.append(f"\nJobs ({len(jobs)})")
    for row in jobs:
        needs = resource_list(row["request"])
        label = f"  {row['id']}  {row['state']:<12}"
        lines.append(label + needs + "\n      " + row["why"])
    if report["more_jobs"]:
        lines.append("  More jobs exist. Use agent-workflows explain CLUSTER.PROC.")
    return "\n".join(lines)


def live(path, job, as_json):
    from htcondor_agent import client, watch
    path = path.expanduser() if path else client.DEFAULT_CONFIG
    if not path.is_file():
        raise ValueError("Configure ~/.config/agent-workflows/config.toml or use --config. "
                         "For a disposable pool, run agent-workflows demo status.")
    try:
        config = client.Config.load(path)
        names = attributes(path.with_suffix(".status.toml"))
    except (OSError, ValueError, TypeError):
        raise ValueError("Check the trusted MCP config and status attribute mapping") from None
    try:
        with closing(watch.MCP(config.command)) as mcp:
            report = snapshot(mcp, job, names)
    except (RuntimeError, EOFError, OSError, TypeError, KeyError, AttributeError, json.JSONDecodeError):
        raise ValueError("Could not read HTCondor. Check the MCP connection and supported tools.") from None
    print(json.dumps(report) if as_json else format_report(report))
