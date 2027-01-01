import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import pool_status as status


class Pool:
    def __init__(self):
        self.ads = [
            dict(Name="slot1@here", Machine="here", Cpus=0, TotalSlotCpus=1, Memory=384,
                 State="Unclaimed", Activity="Idle", SlotType="Partitionable"),
            dict(Name="slot1_1@here", Machine="here", Cpus=1, TotalSlotCpus=1, Memory=128,
                 State="Claimed", Activity="Busy", DynamicSlot=True),
        ]
        self.jobs = [
            dict(ClusterId=1, ProcId=0, JobStatus=2, RemoteHost="slot1_1@here", RequestCpus=1),
            dict(ClusterId=2, ProcId=0, JobStatus=1, RequestCpus=1, RequestMemory=128),
        ]
        self.analysis = dict(total_slots=2, full_matches=2, predicates=[])
        self.calls = []
        self.more = False

    def tools(self):
        return {"query_pool", "query_jobs", "analyze_job_match"}

    def __call__(self, tool, **args):
        self.calls.append((tool, args))
        if tool == "query_pool":
            return dict(ads=self.ads, has_more=self.more)
        if tool == "query_jobs":
            return dict(jobs=self.jobs, has_more=self.more)
        if tool == "analyze_job_match":
            if self.analysis is None:
                raise RuntimeError("private server error")
            return dict(result=self.analysis)
        raise AssertionError(tool)


class StatusTest(unittest.TestCase):
    def setUp(self):
        self.pool = Pool()

    def test_explains_contention_and_counts_parent_only(self):
        result = status.snapshot(self.pool)
        host, = result["machines"]
        self.assertEqual((host["idle_cpus"], host["total_cpus"]), (0, 1))
        running, waiting = result["jobs"]
        self.assertIn("slot1_1@here", running["why"])
        self.assertIn("cpu", waiting["observations"])
        self.assertIn("2/2", waiting["why"])
        self.assertIn("0/1 CPUs idle", status.format_report(result))
        self.assertIn("Busy with job 1.0", status.format_report(result))
        self.assertIn("no idle CPUs", waiting["why"])
        self.assertEqual([c[0] for c in self.pool.calls],
                         ["query_pool", "query_jobs", "analyze_job_match"])
        self.assertIn("JobStatus != 4", self.pool.calls[1][1]["constraint"])
        self.assertEqual(self.pool.calls[2][1], {"job_id": "2.0"})

    def test_no_overcount_with_multiple_jobs_and_slots(self):
        self.pool.ads[0].update(Cpus=2, TotalSlotCpus=3)
        self.pool.ads[1].pop("DynamicSlot")
        self.pool.ads[1].update(SlotType="Dynamic")
        self.pool.ads.append(dict(Name="slot2@here", Machine="here", State="Claimed",
                                  Activity="Busy", Cpus=1, TotalSlotCpus=1))
        host, = status.snapshot(self.pool)["machines"]
        self.assertEqual((host["idle_cpus"], host["total_cpus"]), (2, 4))
        self.pool.ads[0].pop("Activity")
        result = status.snapshot(self.pool)
        self.assertIsNone(result["machines"][0]["idle_cpus"])
        self.assertFalse(result["jobs"][1]["observations"])

    def test_no_output_of_secrets_or_unknown_hold_text(self):
        self.pool.jobs += [dict(ClusterId=3, ProcId=0, JobStatus=5, HoldReasonCode=1,
                                HoldReason="private /path", Args="private")]
        self.pool.jobs[0]["RemoteHost"] = "\x1bprivate"
        self.pool.analysis["predicates"] = [dict(source="private")]
        self.pool.ads[0]["Environment"] = "private"
        result = status.snapshot(self.pool)
        self.assertNotIn("private", json.dumps(result))
        self.assertNotIn("private", status.format_report(result))
        self.assertIn("hold code 1", result["jobs"][2]["why"])
        for _, call in self.pool.calls:
            self.assertFalse({"Cmd", "Args", "Environment", "HoldReason"} & set(call.get("projection", ())))

    @patch("pool_status.time.time", return_value=1000)
    def test_custom_attrs_for_one_worker_inference_and_game(self, _):
        self.pool.ads[0].update(Cpus=1, GPUs=1, Memory=2048, LocalLimit=0, AgentGPUChecked=995,
                                LocalBusy=2, InferenceChecked=990, InferenceKnown=True,
                                InferenceQueued=0, InferenceLeases=0,
                                GameKnown=True, GameChecked=995, GameActive=True, GameUntil=1050)
        self.pool.jobs = [dict(self.pool.jobs[1], RequestGPUs=1, Peak=1024)]
        self.pool.analysis.update(full_matches=0, narrowing_predicate_index=-1, predicates=[
            dict(source='(TARGET.OpSys == "LINUX")', matched=1, sample_matched_hosts=["slot1@here"]),
            dict(source="private", matched=0, sample_matched_hosts=[])])
        names = dict(AgentBatchLimitMiB="LocalLimit", AgentPeakVRAMMiB="Peak",
                     InferenceInFlight="LocalBusy")
        names.update({key: key for key in status.OPTIONAL if key not in names})
        result = status.snapshot(self.pool, "2.0", names)
        job, = result["jobs"]
        self.assertIn("slot1@here", job["why"])
        self.assertEqual(job["observations"]["inference"], "inference active")
        self.assertIn("gaming", job["observations"]["desktop"])
        self.assertIn("0 MiB, need 1024", job["observations"]["vram"])
        self.assertIn("LocalLimit", self.pool.calls[0][1]["projection"])
        self.assertEqual(self.pool.calls[1][1]["constraint"], "ClusterId == 2 && ProcId == 0")
        self.pool.ads[0].update(GameActive=False, InferenceChecked=970)
        job, = status.snapshot(self.pool, "2.0", names)["jobs"]
        self.assertIn("cooldown", job["why"])
        self.assertIn("inference unknown", job["why"])
        self.assertIn("no fresh batch", job["why"])

    def test_init_policy_explains_opted_in_job_and_only_that_job(self):
        self.pool.ads[0].update(AgentPreset="inference", AgentGPUMode="reserved",
                                AgentMaxJobCpus=1, Cpus=8, TotalSlotCpus=9, GPUs=1)
        self.pool.jobs[1].update(AgentPoolJob=True, RequestCpus=2, RequestGPUs=1)
        report = status.snapshot(self.pool)
        self.assertIn("inference preset", status.format_report(report))
        self.assertIn("per-job CPU limit 1", report["jobs"][1]["why"])
        self.assertIn("GPUs reserved", report["jobs"][1]["why"])
        self.pool.jobs[1].pop("AgentPoolJob")
        self.assertFalse(status.snapshot(self.pool)["jobs"][1]["observations"])

    def test_policy_distinguishes_plan_from_activity_and_expires(self):
        ad = dict(AgentInference="share", AgentGPUChecked=101, AgentBatchLimitMiB=6000,
                  AgentDesktopReason="gaming", AgentDesktopKnown=True, AgentDesktopChecked=100)
        fresh = status.policy(ad, 102)
        self.assertEqual(fresh, dict(desktop="gaming", inference_plan="share", batch_mib=6000))
        for now in (99, 131):
            old = status.policy(ad, now)
            self.assertEqual(old["desktop"], "unknown")
            self.assertIsNone(old["batch_mib"])
            self.assertEqual(old["inference_plan"], "unknown")

    def test_missing_optional_tool_and_analysis_failure(self):
        self.pool.analysis = None
        for tools in (self.pool.tools(), {"query_pool", "query_jobs"}):
            with patch.object(self.pool, "tools", return_value=tools):
                job = status.snapshot(self.pool)["jobs"][1]
                self.assertIsNone(job["match"])
                self.assertIn("unavailable", job["why"])
                self.assertIn("cpu", job["observations"])
                self.assertNotIn("private", json.dumps(job))

    def test_analysis_is_bounded_and_truncation_visible(self):
        self.pool.jobs = [dict(self.pool.jobs[1], ClusterId=i) for i in range(12)]
        self.pool.more = True
        report = status.snapshot(self.pool)
        self.assertEqual(sum(n == "analyze_job_match" for n, _ in self.pool.calls), status.MAX_ANALYSES)
        self.assertIn("explain 11.0", report["jobs"][-1]["why"])
        self.assertTrue(report["more_slots"] and report["more_jobs"])
        self.assertIn("partial", status.format_report(report))

    def test_explicit_id_and_invalid_reply(self):
        for bad in ("1.0 || true", "1.0\n", "-1.0", "x", "1"):
            with self.assertRaises(ValueError):
                status.snapshot(self.pool, bad)
        self.assertEqual(self.pool.calls, [])
        self.pool.jobs = []
        with self.assertRaisesRegex(ValueError, "not found"):
            status.snapshot(self.pool, "2.0")
        self.pool.jobs = [{"ClusterId": 2, "ProcId": 0}]
        with self.assertRaisesRegex(ValueError, "Invalid job"):
            status.snapshot(self.pool)
        self.pool.ads = [None]
        with self.assertRaisesRegex(ValueError, "Invalid scheduler"):
            status.snapshot(self.pool)

    def test_exit_code_alone_does_not_verify_completion(self):
        self.pool.jobs = [dict(ClusterId=2, ProcId=0, JobStatus=4, ExitCode=0)]
        job, = status.snapshot(self.pool, "2.0")["jobs"]
        self.assertIn("unverified", job["why"])
        self.pool.jobs[0].update(ExitBySignal=True)
        job, = status.snapshot(self.pool, "2.0")["jobs"]
        self.assertIn("signal", job["why"])

    @unittest.skipIf(sys.version_info < (3, 11), "pool config requires Python 3.11")
    def test_attribute_names_only(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "site.status.toml"
            self.assertEqual(status.attributes(path), {})
            path.write_text('[attributes]\nAgentGPUChecked = "LocalTime"')
            self.assertEqual(status.attributes(path), {"AgentGPUChecked": "LocalTime"})
            for key, value in (("AgentGPUChecked", "time()"), ("Unknown", "X")):
                path.write_text(f'[attributes]\n{key} = "{value}"')
                with self.assertRaises(ValueError):
                    status.attributes(path)
