import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import setup
import workstation_init as wizard


class WizardTest(unittest.TestCase):
    def parse(self, *args):
        parser = argparse.ArgumentParser()
        wizard.add_parser(parser.add_subparsers())
        return parser.parse_args(["init", *args])

    def test_guided_gaming_setup(self):
        args = self.parse()
        answers = ["1", "lab", "desk", "", "Game.exe, Play", "invalid", "90", "30", "2"]
        with patch("builtins.input", side_effect=answers), contextlib.redirect_stdout(io.StringIO()):
            wizard.wizard(args)
        self.assertEqual((args.preset, args.gpu), ("gaming", "reserved"))
        self.assertEqual(args.game, ["Game.exe", "Play"])
        self.assertEqual((args.idle_seconds, args.cooldown_seconds, args.max_cpus), (90, 30, 2))

    def test_no_default_write_or_implicit_confirmation(self):
        with patch("builtins.input", return_value=""):
            self.assertEqual(wizard.prompt("Save?", "no", ("yes", "no")), "no")
        with self.assertRaisesRegex(ValueError, "preset"):
            wizard.run(self.parse("--yes"), None, None)

    def test_declining_leaves_no_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "choice"
            args = self.parse("--preset", "batch", "--pool", "lab", "--name", "test",
                              "--max-cpus", "1", "--gpu", "reserved")
            with patch("sys.stdin.isatty", return_value=True), patch("builtins.input", return_value="n"), \
                    patch.object(wizard, "plan", return_value=(folder, {"startd.cfg": "test"}, [], [])), \
                    contextlib.redirect_stdout(io.StringIO()):
                wizard.run(args, None, None)
            self.assertFalse(folder.exists())

    def test_existing_settings_and_race_are_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            pending = wizard.pending(folder, {"first": "new", "second": "next"})
            (folder / "second").write_text("mine")
            with self.assertRaises(FileExistsError):
                wizard.save(folder, pending)
            self.assertFalse((folder / "first").exists())
            self.assertEqual((folder / "second").read_text(), "mine")
            with self.assertRaisesRegex(ValueError, "Preserving"):
                wizard.pending(folder, pending)

    @unittest.skipIf(os.name == "nt", "symlinks may require privileges")
    def test_dangling_symlinks_are_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "startd.cfg").symlink_to(folder / "target")
            with self.assertRaises(ValueError):
                wizard.pending(folder, {"startd.cfg": "new"})
            self.assertFalse((folder / "target").exists())


@unittest.skipUnless(sys.version_info >= (3, 11) and (setup.ROOT / "packages").is_dir(),
                     "needs Python 3.11+ and the offline kit")
class InstalledInitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.prefix = cls.root / "installation"
        with contextlib.redirect_stdout(io.StringIO()):
            setup.manage("install", cls.prefix, "distributed", False)
        cls.cli = cls.prefix / "bin" / ("agent-workflows.cmd" if os.name == "nt" else "agent-workflows")

    def setUp(self):
        self.directory = self.root / self._testMethodName
        self.env = dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root))

    def invoke(self, *flags, success=True, folder=None):
        cmd = [str(self.cli), "init", "--json", "--output-dir", str(folder or self.directory), *flags]
        result = subprocess.run(cmd, env=self.env, stdin=subprocess.DEVNULL, text=True,
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode == 0, success, (result.stderr, result.stdout))
        data = json.loads(result.stdout)
        self.assertIn("outcome" if success else "error", data)
        return data

    def test_desktop_round_trip_and_heartbeat(self):
        import tomllib
        args = ("--preset", "gaming", "--name", "desk", "--pool", "home",
                "--game", 'Game "A"', "--game", "streamingclient",
                "--idle-seconds", "120", "--cooldown-seconds", "45")
        result = self.invoke(*args)
        self.assertEqual(result["outcome"], "preview")
        self.assertFalse(self.directory.exists())
        saved = self.invoke(*args, "--yes")
        self.assertFalse(saved["activated"])
        self.assertEqual(saved["files"], result["files"])
        self.assertIn("$(START)", saved["files"]["startd.cfg"])
        path = self.directory / "worker.toml"
        profile = tomllib.loads(path.read_text(encoding="utf-8"))
        self.assertIn('Game "A"', profile["games"])
        self.assertEqual(profile["games"].count("streamingclient"), 1)
        self.assertEqual(profile["pool"], "home")
        if os.name != "nt":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.invoke(*args, "--yes")["outcome"], "unchanged")
        self.assertIn("Preserving", self.invoke(*args, "--max-cpus", "3")["conflict"])
        self.invoke(*args, "--max-cpus", "3", "--yes", success=False)
        self.assertEqual(self.invoke(*args, "--yes")["outcome"], "unchanged")
        for expected, idle, last, age in [("idle", 200, 100, 0), ("gaming", 200, 0, 0),
                                          ("cooldown", 200, 30, 0), ("interactive", 90, 100, 0),
                                          ("unknown", 200, 100, 40)]:
            now = int(time.time())
            sample = dict(checked=now-age, idle_seconds=idle, gaming=expected == "gaming",
                          last_game=now-last)
            (self.directory / "activity.json").write_text(json.dumps(sample))
            output = subprocess.check_output([str(self.cli), "pool", "workstation", "inspect", str(path)],
                                             env=self.env, text=True)
            self.assertEqual(json.loads(output)["AgentDesktopReason"], expected)
        self.assertEqual(setup.installed(self.prefix), "distributed")

    def test_reserved_and_dedicated(self):
        inference = self.invoke("--preset", "inference")["files"]
        self.assertEqual(set(inference), {"startd.cfg"})
        self.assertIn("TARGET.RequestCpus <= 1", inference["startd.cfg"])
        self.assertIn("TARGET.RequestGPUs =?= 0", inference["startd.cfg"])
        self.assertIn("TARGET.AgentPoolJob =!= True", inference["startd.cfg"])
        batch = self.invoke("--preset", "batch", "--gpu", "dedicated", "--max-cpus", "4")
        cfg = batch["files"]["startd.cfg"]
        self.assertIn("AgentGPU = true", cfg)
        self.assertIn("TARGET.RequestCpus <= 4", cfg)
        self.assertNotIn("SUSPEND =", cfg)

    def test_shared_ledger_is_never_created_or_probed(self):
        ledger = self.directory / "ledger.json"
        saved = self.invoke("--preset", "inference", "--gpu", "shared", "--server",
                            "http://127.0.0.1:8001", "--model", "chat", "--cold-mib", "4096",
                            "--state", str(ledger), "--yes")
        self.assertFalse(ledger.exists())
        self.assertIn("AgentBatchLimitMiB", saved["files"]["startd.cfg"])
        self.assertIn("cold_mib = 4096", saved["files"]["worker.toml"])
        self.assertFalse((self.directory / "activity.json").exists())

    def test_bad_settings_do_not_create_files(self):
        for params in (("--name", "../bad"), ("--game", "path/game"), ("--idle-seconds", "0"),
                       ("--cooldown-seconds", "-1"), ("--max-cpus", "-1"), ("--gpu", "dedicated"),
                       ("--gpu", "shared"), ("--model", "unused"), ("--launcher", "ignored")):
            self.invoke("--preset", "gaming", "--yes", *params, success=False)
        error = self.invoke("--preset", "gaming", "--yes", "--gpu", "shared", "--model", "m",
                            "--server", "http://operator@localhost", "--cold-mib", "64",
                            "--state", str(self.directory / "ledger.json"), success=False)
        self.assertNotIn("operator@", error["error"])
        self.invoke("--yes", "--preset", "batch", folder=self.prefix / "custom", success=False)
        self.assertFalse(self.directory.exists())
        self.assertEqual(setup.installed(self.prefix), "distributed")

    @unittest.skipUnless(os.environ.get("AGENT_WORKFLOWS_TEST_COMPOSE") == "1",
                         "opt in to a Docker Compose build and HTCondor policy checks")
    def test_startd_policy_in_htcondor(self):
        plans = [
            self.invoke("--preset", "gaming", "--max-cpus", "2"),
            self.invoke("--preset", "inference"),
            self.invoke("--preset", "inference", "--gpu", "shared", "--server", "http://127.0.0.1:8001",
                        "--model", "chat", "--cold-mib", "4096", "--state", str(self.directory / "ledger")),
            self.invoke("--preset", "batch", "--gpu", "dedicated", "--max-cpus", "12"),
        ]
        script = Path(__file__).with_name("check_rules.py").read_text(encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
        env["COMPOSE_PROJECT_NAME"] = "agent-workflows-demo"
        subprocess.run(["docker", "compose", "-f", "compose.yaml", "run", "--rm", "--build", "-T",
                        "--entrypoint", "/usr/bin/python3", "sandbox", "-B", "-c", script],
                       cwd=self.prefix / "pool", env=env, check=True, text=True, input=json.dumps(plans))

    def test_status_client_only(self):
        import tomllib
        self.invoke("--preset", "client", "--launcher", sys.executable, "--client", "claude", "--yes")
        path = self.directory / "config.toml"
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["command"], [sys.executable])
        self.assertEqual(data["clients"], ["claude"])
        self.assertFalse(data["allow_resume"])
        self.assertEqual(list(self.directory.iterdir()), [path])
        self.invoke("--preset", "client", "--launcher", sys.executable, "--yes", success=False)
