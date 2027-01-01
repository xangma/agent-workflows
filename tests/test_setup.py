import contextlib
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import bundle
import setup


def command(prefix, name, *args):
    exe = prefix / "bin" / name
    if sys.platform == "win32":
        exe = exe.with_suffix(".cmd")
    return subprocess.check_output([str(exe), *args], cwd=prefix.parent, text=True)


class SetupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.prefix = self.root / "user's tools"
        for item in ("GUIDE.md", "manifest.json", "LICENSE", "skills/agent-workflows/SKILL.md",
                     *setup.CLI_FILES):
            path = self.root / item
            path.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(setup.ROOT / item, path)
        packages = {}
        (self.root / "packages").mkdir()
        for name, spec in setup.PACKAGES.items():
            asset = self.root / "packages" / (spec["root"] + ".zip")
            with zipfile.ZipFile(asset, "w") as z:
                for entry in spec["commands"].values():
                    z.writestr(spec["root"] + "/" + entry, "def main(): print('works')\n")
            packages[name] = dict(spec, sha256=hashlib.sha256(asset.read_bytes()).hexdigest())
            if name == "worktrees":
                self.asset = asset
        for mocked in (patch.object(setup, "ROOT", self.root),
                       patch.object(setup, "PACKAGES", packages),
                       patch.object(setup, "git_supported", return_value=True),
                       patch("urllib.request.urlopen", side_effect=AssertionError("network"))):
            mocked.start()
            self.addCleanup(mocked.stop)

    def manage(self, action, profile=None, dry=False):
        with contextlib.redirect_stdout(io.StringIO()):
            setup.manage(action, self.prefix, profile, dry)

    def test_dry_run_does_not_install_or_read_archives(self):
        with patch.object(setup, "read_package", side_effect=AssertionError("read package")):
            self.manage("install", dry=True)
        self.assertFalse(self.prefix.exists())

    def test_profile_upgrade_and_uninstall(self):
        self.manage("install", "shared")
        self.assertFalse((self.prefix / "pool").exists())
        self.assertIn("--shared", (self.prefix / "AGENTS.md").read_text())
        self.assertEqual(command(self.prefix, "agent-workflows", "handoff").strip(), "works")
        self.manage("upgrade")
        self.assertEqual(setup.installed(self.prefix), "shared")
        if sys.version_info >= (3, 11):
            self.manage("upgrade", "gpu")
            self.assertTrue((self.prefix / "pool/poolctl.py").exists())
            self.assertIn("VRAM", (self.prefix / "AGENTS.md").read_text())
        self.manage("uninstall", dry=True)
        self.assertTrue(self.prefix.exists())
        self.manage("uninstall")
        self.assertFalse(self.prefix.exists())

    def test_cli_only_replaces_old_launchers_without_refreshing_packages(self):
        self.manage("install", "shared")
        prefix = self.prefix
        manifest = dict(setup.MANIFEST, version="legacy")
        (prefix / "manifest.json").write_text(json.dumps(manifest))
        for item in (prefix / "bin").iterdir():
            item.unlink()
        for old in ("agent-handoff", "agent-coordination"):
            (prefix / "bin" / old).write_text("legacy launcher")
        for item in setup.CLI_FILES:
            (prefix / item).unlink()
        receipt = prefix / setup.RECEIPT
        receipt.write_text(json.dumps(dict(product="agent-workflows", profile="shared",
                                           version="legacy", files=setup.inventory(prefix))))
        before = setup.inventory(prefix / "worktrees")
        with patch.object(setup, "read_package", side_effect=AssertionError("network")):
            with self.assertRaisesRegex(ValueError, "current profile"):
                setup.manage("upgrade", prefix, "local", False, keep_packages=True)
            with contextlib.redirect_stdout(io.StringIO()):
                setup.manage("upgrade", prefix, None, False, keep_packages=True)
        self.assertEqual(setup.installed(prefix), "shared")
        self.assertEqual(before, setup.inventory(prefix / "worktrees"))
        self.assertEqual([item.stem for item in (prefix / "bin").iterdir()], ["agent-workflows"])
        self.assertEqual(json.loads(receipt.read_text())["version"], "legacy")
        self.assertEqual(json.loads(receipt.read_text())["cli_version"], setup.CLI_VERSION)
        self.assertEqual(command(prefix, "agent-workflows", "coordination").strip(), "works")
        with self.assertRaises(subprocess.CalledProcessError) as error:
            command(prefix, "agent-workflows", "status", "--json")
        self.assertIn("distributed", json.loads(error.exception.output)["error"])

    def test_corrupt_package_preserves_install(self):
        self.manage("install")
        self.asset.write_bytes(b"damaged update")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.manage("upgrade", "shared")
        self.assertEqual(setup.installed(self.prefix), "local")

    def test_refuse_unmanaged_or_modified_files(self):
        self.prefix.mkdir()
        with self.assertRaisesRegex(ValueError, "Unmanaged"):
            self.manage("install")
        self.prefix.rmdir()
        self.manage("install")
        extra = self.prefix / "notes"
        extra.write_text("mine")
        with self.assertRaisesRegex(ValueError, "Files changed"):
            self.manage("uninstall")
        self.assertEqual(extra.read_text(), "mine")
        extra.unlink()
        (self.prefix / "AGENTS.md").write_text("my edits")
        with self.assertRaisesRegex(ValueError, "Files changed"):
            self.manage("upgrade")
        self.assertEqual((self.prefix / "AGENTS.md").read_text(), "my edits")

    @unittest.skipIf(sys.platform == "win32", "symlink creation may require privileges")
    def test_symlinks_not_followed(self):
        self.prefix.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.manage("install")

    def test_missing_git_is_actionable(self):
        with patch.object(setup, "git_supported", return_value=False):
            with self.assertRaisesRegex(ValueError, "merge-tree"):
                self.manage("install")

    def test_existing_replay_is_preserved(self):
        path = self.root / "existing.html"
        path.write_text("mine")
        with self.assertRaisesRegex(ValueError, "new HTML"):
            setup.demo("pipeline", path)
        self.assertEqual(path.read_text(), "mine")


class BundleTest(unittest.TestCase):
    def test_local_guide_links_are_bundled(self):
        # Check the relative links and images a reader can follow offline.
        for doc in ("README.md", "GUIDE.md", "AGENTS.md"):
            self.assertIn(doc, bundle.SOURCES)
            text = (setup.ROOT / doc).read_text(encoding="utf-8")
            for path in re.findall(r"\]\(([^)#\s]+)", text):
                if "://" not in path:
                    self.assertIn(path, bundle.SOURCES, f"{doc} links to {path}")
                    self.assertTrue((setup.ROOT / path).is_file(), path)

    @unittest.skipUnless((setup.ROOT / "packages").is_dir(), "requires the offline kit")
    def test_released_commands_on_real_project(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
                "urllib.request.urlopen", side_effect=AssertionError("network")):
            base = Path(tmp)
            prefix = base / "install"
            profile = "distributed" if sys.version_info >= (3, 11) else "local"
            setup.manage("install", prefix, profile, False)
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=base, check=True)
            subprocess.run(["git", "-c", "user.name=Tester", "-c", "user.email=test@example.test",
                            "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "Test"],
                           cwd=base, check=True)
            self.assertEqual(json.loads(command(prefix, "agent-workflows", "coordination", "ada"))["peers"], [])
            command(prefix, "agent-workflows", "coordination", "ada", "--leave")
            preview = command(prefix, "agent-workflows", "handoff", "HEAD", "HEAD")
            self.assertEqual(json.loads(preview)["status"], "clean")
            self.assertIn("agent-workflows handoff", command(prefix, "agent-workflows", "handoff", "--help"))
            if profile == "distributed":
                self.assertIn("exit 0", command(prefix, "agent-workflows", "pool", "demo"))
                for action in (["status"], ["explain", "42.0"]):
                    with self.assertRaises(subprocess.CalledProcessError) as error:
                        command(prefix, "agent-workflows", *action, "--config", str(base / "missing"), "--json")
                    self.assertIn("demo status", json.loads(error.exception.output)["error"])
                self.assertEqual(setup.installed(prefix), profile)
            setup.manage("uninstall", prefix, None, False)
