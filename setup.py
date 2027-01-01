"""Try or install Agent Workflows. This is a standalone CLI, not a pip project."""
import argparse
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile


ROOT = Path(__file__).resolve().parent
MANIFEST = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
PACKAGES = MANIFEST["packages"]
PROFILES = MANIFEST["profiles"]
PREFIX = Path.home() / ".local/share/agent-workflows"
RECEIPT = ".agent-workflows.json"
COMPOSE = {"pool": [], "desktop": ["--workstation-demo"], "gpu": ["--gpu-demo"]}
DEMOS = ("local", "shared", "completion", *COMPOSE, "pipeline", "status")
CLI_FILES = ("setup.py", "pool_status.py", "status_demo.py", "workstation_init.py",
             "pipeline.py", "replay.py")
COMMANDS = {
    "coordination": ("worktrees", "agent-coordination", "report recent edits and file overlaps"),
    "handoff": ("worktrees", "agent-handoff", "preview a Git merge or recheck tested IDs"),
    "pool": ("pool", "htcondor-agent", "render jobs, inspect receipts and configure workers"),
}
CONFIG = Path.home() / ".config/agent-workflows/config.toml"
CLI_VERSION = "0.1.0rc3.dev1"


def read_package(name):
    spec = PACKAGES[name]
    asset = ROOT / "packages" / (spec["root"] + ".zip")
    if asset.is_file():
        data = asset.read_bytes()
    else:
        print("Downloading", spec["url"], file=sys.stderr, flush=True)
        with urllib.request.urlopen(spec["url"], timeout=45) as response:
            data = response.read(16 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != spec["sha256"]:
        raise ValueError(f"SHA-256 mismatch for {name}. Check the release and try a fresh bundle.")
    return data


def unpack(name, parent):
    # Installed demos operate on a temporary copy, including in offline use.
    if (ROOT / RECEIPT).is_file() and (ROOT / name).is_dir():
        installed(ROOT)
        return shutil.copytree(ROOT / name, parent / name)
    # Only a byte-for-byte match with the pinned release reaches the extractor.
    with zipfile.ZipFile(io.BytesIO(read_package(name))) as archive:
        archive.extractall(parent)
    dest = parent / name
    (parent / PACKAGES[name]["root"]).rename(dest)
    return dest


def git_supported():
    if not shutil.which("git"):
        return False
    output = subprocess.run(["git", "merge-tree", "-h"], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, errors="replace").stdout
    return all(flag in output for flag in ("--write-tree", "--name-only", "-z"))


def prerequisites(names):
    needs = []
    if sys.version_info < ((3, 11) if "pool" in names else (3, 9)):
        needs.append("Python 3.11+" if "pool" in names else "Python 3.9+")
    try:
        import sqlite3  # noqa: F401
    except ImportError:
        needs.append("Python with sqlite3")
    if "worktrees" in names and not git_supported():
        needs.append("Git with merge-tree --write-tree --name-only -z")
    if needs:
        raise ValueError("Required for this selection: " + ", ".join(needs))


def has_compose():
    return bool(shutil.which("docker") and subprocess.run(
        ["docker", "compose", "version"], stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, timeout=10).returncode == 0)


def doctor(prefix, profile):
    print(f"Agent Workflows CLI {CLI_VERSION}  |  Kit {MANIFEST['version']}  |  Python {sys.version.split()[0]}")
    print("Installed:", installed(prefix) or "none", "at", prefix)
    for label, commands in [("Agent commands", ("codex", "claude", "gemini", "agy")),
                            ("Optional tools", ("ssh", "condor_submit", "condor_status",
                                                "nvidia-smi", "rocm-smi"))]:
        print(label + " on PATH:", ", ".join(c for c in commands if shutil.which(c)) or "none")
    print("Docker Compose:", "available" if has_compose() else "missing (optional)")
    prerequisites(PROFILES[profile])
    print("Ready for", profile, "installation. No hosts, GPUs or accounts were queried.")


def demo(which, replay=None, as_json=False):
    pipeline = which == "pipeline"
    status = which == "status"
    if as_json and not status:
        raise ValueError("Use --json with demo status.")
    worktrees = which in ("local", "shared")
    name = "worktrees" if worktrees else "pool"
    if replay and (not pipeline or replay.exists()):
        raise ValueError("Use --replay with pipeline and a new HTML filename.")
    if which in COMPOSE or pipeline or status:
        if not has_compose():
            command = "agent-workflows" if (ROOT / RECEIPT).is_file() else "python3 setup.py"
            raise ValueError(f"Install Docker Compose or use '{command} demo completion'.")
        cmd = ["docker", "compose", "-f", "compose.yaml"]
        if pipeline or status:
            prerequisites(PROFILES["distributed"] if pipeline else ["pool"])
            cmd += ["build", "sandbox"]
        else:
            cmd += ["run", "--rm", "--build", "-T", "sandbox", *COMPOSE[which]]
    else:
        prerequisites([name])
        cmd = [sys.executable, "-B", "demo.py" if worktrees else "poolctl.py"]
        if which == "shared":
            cmd.append("--shared")
        elif which == "completion":
            cmd.append("demo")
    with tempfile.TemporaryDirectory(prefix="agent-workflows-") as tmp:
        src = unpack(name, Path(tmp))
        env = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
        env["COMPOSE_PROJECT_NAME"] = "agent-workflows-demo"
        # A caller's Git environment must never redirect the demo to a real index.
        if worktrees or pipeline:
            env = {k: v for k, v in env.items() if not k.startswith("GIT_")}
            env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        subprocess.run(cmd, cwd=src, env=env, check=True, stdout=sys.stderr if status else None)
        if status:
            for file in ("pool_status.py", "status_demo.py"):
                shutil.copyfile(ROOT / file, Path(tmp) / file)
            runner = [sys.executable, "-IBu", str(Path(tmp) / "status_demo.py")]
            if as_json:
                runner.append("--json")
            subprocess.run(runner, cwd=src, env=env, check=True)
        if pipeline:
            unpack("worktrees", Path(tmp))
            script = shutil.copyfile(ROOT / "pipeline.py", Path(tmp) / "pipeline.py")
            runner = [sys.executable, "-IBu", str(script)]
            if replay:
                shutil.copyfile(ROOT / "replay.py", Path(tmp) / "replay.py")
                runner.append(str(replay.absolute()))
            subprocess.run(runner, cwd=src, env=env, check=True)


def inventory(path):
    files = {}
    for item in path.rglob("*"):
        key = item.relative_to(path).as_posix()
        if item.is_symlink():
            raise ValueError(f"Unexpected symlink at {item}. Preserving the installation.")
        if item.is_dir():
            files[key] = "directory"
        elif not item.is_file():
            raise ValueError(f"Unexpected file type at {item}. Preserving the installation.")
        elif key != RECEIPT:
            files[key] = hashlib.sha256(item.read_bytes()).hexdigest()
    return files


def installed(prefix):
    if prefix.is_symlink():
        raise ValueError(f"Refusing symlink {prefix}")
    if not prefix.exists():
        return None
    marker = prefix / RECEIPT
    if not marker.is_file() or marker.is_symlink():
        raise ValueError(f"Unmanaged path {prefix}. Choose a new --prefix.")
    saved = json.loads(marker.read_text(encoding="utf-8"))
    if saved.get("product") != "agent-workflows" or saved.get("profile") not in PROFILES:
        raise ValueError(f"Unrecognised installation in {prefix}")
    if inventory(prefix) != saved.get("files"):
        raise ValueError(f"Files changed in {prefix}. Preserving them. Move your changes out first.")
    return saved["profile"]


def launcher(dest, name, script):
    # Absolute paths keep the caller's checkout as the working directory.
    if os.name == "nt":
        content = f'@echo off\n"{sys.executable}" -EsB "{script}" %*\n'
        (dest / (name + ".cmd")).write_text(content, encoding="utf-8")
    else:
        exe = dest / name
        command = shlex.join([sys.executable, "-EsB", str(script)])
        exe.write_text(f'#!/bin/sh\nexec {command} "$@"\n', encoding="utf-8")
        exe.chmod(0o755)


def instructions(profile):
    lines = ["# Agent Workflows", ""]
    if profile == "local":
        lines.append("Use `agent-workflows coordination ALIAS` in each linked Git worktree.")
    else:
        lines.extend([
            "Use `agent-workflows coordination ALIAS` for linked Git worktrees.",
            "For a configured board across clones, add `--shared --machine MACHINE",
            "--token-file PATH`. Keep the key private. Never print it.",
        ])
    lines.extend([
        "Use unique aliases. Check in again after editing tracked files. Act on",
        "overlap notices as advice. Withdraw with the same command plus `--leave`.",
        "",
        "Run `agent-workflows handoff SOURCE TARGET`. Stop on conflict or unknown status.",
        "Test the combined tree. Record both commit IDs, tree ID, command and",
        "result. Recheck with `agent-workflows handoff SOURCE TARGET --expect SOURCE_ID",
        "TARGET_ID TREE_ID`. Retest if stale. A pass grants no merge permission.",
    ])
    if "pool" in PROFILES[profile]:
        lines.extend([
            "", "Use `agent-workflows init --preset gaming --json` to preview a workstation.",
            "Review the intended policy before saving. Activation is a separate operator step.",
            "For read-only job and machine status use `agent-workflows status --json`.",
            "Use `agent-workflows explain CLUSTER.PROC` to review a queued job.",
            "For authorised batch work, use `agent-workflows pool render` with site",
            "limits and the configured HTCondor client. Record the job IDs and",
            "watch completion. Verify every exit code, stdout, stderr and expected",
            "output before reporting success. Keep passive delivery by default.",
        ])
    if profile == "gpu":
        lines.extend([
            "", "Use a fresh per-device reading and a peak VRAM budget. Respect",
            "existing reservations and inference activity. Defer on unknown state.",
        ])
    return "\n".join(lines) + "\n"


def prepare(stage, prefix, profile, *, keep_packages=False):
    # A CLI-only upgrade preserves the installed manifest and exact dependency
    # trees for integrations that verify these pins independently.
    manifest = prefix / "manifest.json" if keep_packages else ROOT / "manifest.json"
    kit = json.loads(manifest.read_text(encoding="utf-8")) if keep_packages else MANIFEST
    if kit["profiles"][profile] != PROFILES[profile]:
        raise ValueError("Incompatible installed profile")
    (stage / "bin").mkdir()
    for name in PROFILES[profile]:
        spec = kit["packages"][name]
        if spec["commands"] != PACKAGES[name]["commands"]:
            raise ValueError("Incompatible component layout")
        src = shutil.copytree(prefix / name, stage / name) if keep_packages else unpack(name, stage)
        if keep_packages and inventory(src) != inventory(prefix / name):
            raise ValueError("Component changed during copy. Retry.")
    for doc in ("GUIDE.md", "LICENSE", *CLI_FILES):
        shutil.copyfile(ROOT / doc, stage / doc)
    shutil.copyfile(manifest, stage / "manifest.json")
    skill = Path("skills/agent-workflows/SKILL.md")
    (stage / skill).parent.mkdir(parents=True)
    shutil.copyfile(ROOT / skill, stage / skill)
    launcher(stage / "bin", "agent-workflows", prefix / "setup.py")
    (stage / "AGENTS.md").write_text(instructions(profile), encoding="utf-8")
    saved = dict(product="agent-workflows", version=kit["version"], cli_version=CLI_VERSION,
                 profile=profile, files=inventory(stage))
    (stage / RECEIPT).write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")
    for action, (package, _, _) in COMMANDS.items():
        if package in PROFILES[profile]:
            subprocess.run([sys.executable, "-EsB", str(stage / "setup.py"), action, "--help"],
                           stdout=subprocess.DEVNULL, check=True)


def manage(action, prefix, profile, dry_run, *, keep_packages=False):
    old = installed(prefix)
    previous_receipt = (prefix / RECEIPT).read_bytes() if old else None
    if action == "install" and old:
        raise ValueError("Already installed. Use upgrade to refresh or change profiles.")
    if action != "install" and not old:
        raise ValueError(f"No installation at {prefix}")
    if keep_packages and (action != "upgrade" or (profile and profile != old)):
        raise ValueError("CLI-only upgrade must keep the current profile")
    profile = profile or old or "local"
    print(f"{action.capitalize()} {profile} at {prefix}")
    if action != "uninstall":
        prerequisites(PROFILES[profile])
        pins = (json.loads((prefix / "manifest.json").read_text(encoding="utf-8"))["packages"]
                if keep_packages else PACKAGES)
        print("  Command: agent-workflows", CLI_VERSION)
        if old:
            print("  Replaces managed launchers. Update scripts that call standalone commands.")
        for name in PROFILES[profile]:
            print(" ", name, pins[name]["version"], "(preserved)" if keep_packages else "")
        print("Next steps in GUIDE.md. No shell, agent, Git or service settings change.")
    if dry_run:
        print("Dry run. No downloads or writes.")
        return
    prefix.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=prefix.parent, prefix=".agent-workflows-") as tmp:
        stage = Path(tmp) / "new"
        if action != "uninstall":
            stage.mkdir()
            prepare(stage, prefix, profile, keep_packages=keep_packages)
        if installed(prefix) != old or (old and (prefix / RECEIPT).read_bytes() != previous_receipt):
            raise ValueError("Installation changed during preparation. Retry.")
        # Keep the old installation outside the automatic staging cleanup.
        if old:
            previous = Path(tmp + "-previous")
            prefix.rename(previous)
        if action != "uninstall":
            try:
                stage.rename(prefix)
            except BaseException:
                if old and not prefix.exists():
                    previous.rename(prefix)
                raise
        if old:
            shutil.rmtree(previous)
    if action == "uninstall":
        print("Removed the managed installation.")
        return
    print("For this terminal, run")
    if os.name == "nt":
        print("$env:Path = '" + str(prefix / "bin").replace("'", "''") + ";' + $env:Path")
    else:
        print("export PATH=" + shlex.quote(str(prefix / "bin")) + ':"$PATH"')
    print("Open", prefix / "GUIDE.md", "and follow the", profile, "section.")
    print("Optional project instructions:", prefix / "AGENTS.md")


def menu():
    print("Agent Workflows\n")
    print("1  Try two agents in Git worktrees (default, no installation)")
    print("2  Try two clones with a temporary shared board")
    print("3  Try a completion receipt with a simulated scheduler")
    print("4  Run an isolated HTCondor demo in Docker Compose")
    print("5  Check this machine")
    print("6  Install for this user")
    choice = input("Choose 1-6 or q to quit [1] ").strip() or "1"
    if choice == "q":
        return
    if choice in ("1", "2", "3"):
        return demo(DEMOS[int(choice) - 1])
    if choice == "4":
        which = input("Choose pipeline, status, pool, desktop or gpu [pipeline] ").strip() or "pipeline"
        if which in COMPOSE or which in ("status", "pipeline"):
            return demo(which)
    if choice == "5":
        return doctor(PREFIX, installed(PREFIX) or "local")
    if choice == "6":
        print("local        Linked Git worktrees\nshared       Add an SSH board guide")
        print("distributed  Add HTCondor tools\ngpu          Include GPU sharing guidance")
        profile = input("Choose a profile [local] ").strip() or "local"
        if profile in PROFILES:
            manage("install", PREFIX, profile, True)
            if input("Install now? [y/N] ").lower() == "y":
                manage("install", PREFIX, profile, False)
            return
    raise ValueError("Unknown selection")


def component(action, args):
    package, name, _ = COMMANDS[action]
    path = ROOT / package / PACKAGES[package]["commands"][name]
    if not path.is_file():
        if action == "pool" and not (ROOT / package).is_dir():
            raise ValueError("Use a distributed or gpu installation for pool commands.")
        raise ValueError(f"Missing component for {action}. Check 'agent-workflows doctor'.")
    if action == "pool" and CONFIG.is_file() and not any(a.split("=")[0] == "--config" for a in args):
        args = ["--config", str(CONFIG), *args]
    # Preserve cwd, stdin, JSON output and the delegated program's exit code.
    sys.path.insert(0, str(path.parent))
    sys.argv = ["agent-workflows " + action, *args]
    return importlib.import_module(path.stem).main()


def main():
    active = (ROOT / RECEIPT).is_file()
    if active and len(sys.argv) > 1 and sys.argv[1] in COMMANDS:
        return component(sys.argv[1], sys.argv[2:])
    parser = argparse.ArgumentParser(
        prog="agent-workflows" if active else None,
        description="Inspect HTCondor workstations and jobs, coordinate Git edits and verify handoffs."
        if active else __doc__, allow_abbrev=False)
    parser.add_argument("--version", action="version", version=f"Agent Workflows {CLI_VERSION}")
    sub = parser.add_subparsers(dest="action")
    example = sub.add_parser("demo", help="run a disposable example")
    example.add_argument("which", nargs="?", default="local", choices=DEMOS)
    example.add_argument("--json", action="store_true", help="emit one verified status demo as JSON")
    example.add_argument("--replay", type=Path, help="save a successful pipeline as a new HTML file")
    if active:
        import workstation_init
        workstation_init.add_parser(sub)
        for name, (_, _, help_text) in COMMANDS.items():
            sub.add_parser(name, help=help_text)
        for name, help_text in [("status", "show machines, active jobs and placement reasons"),
                                ("explain", "explain one job by cluster.process ID")]:
            query = sub.add_parser(name, help=help_text, allow_abbrev=False)
            if name == "explain":
                query.add_argument("job", help="job ID, for example 42.0")
            query.add_argument("--config", type=Path, help="trusted HTCondor MCP configuration")
            query.add_argument("--json", action="store_true", help="output structured data")
    for action, help_text in [("doctor", "check local prerequisites"),
                              ("install", "install into a new user directory"),
                              ("upgrade", "apply this release, keeping the profile by default"),
                              ("uninstall", "remove an unchanged managed installation")]:
        if active and action != "doctor":
            continue
        command = sub.add_parser(action, help=help_text)
        if action == "upgrade":
            command.add_argument("--cli-only", action="store_true",
                                 help="replace launchers and guides, preserve installed component pins")
        command.add_argument("--prefix", type=Path, default=ROOT if active else PREFIX)
        if action != "uninstall":
            command.add_argument("--profile", choices=PROFILES)
        if action != "doctor":
            command.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not args.action:
        return menu() if not active and sys.stdin.isatty() else parser.print_help()
    if args.action == "demo":
        return demo(args.which, args.replay, args.json)
    if args.action in ("init", "status", "explain"):
        if not (ROOT / "pool").is_dir():
            raise ValueError("Requires the distributed or gpu profile. From your kit run "
                             "python3 setup.py upgrade --profile distributed with the same prefix.")
        sys.path.insert(0, str(ROOT / "pool"))
        if args.action == "init":
            return workstation_init.run(args, CONFIG, ROOT / "pool" / "poolctl.py")
        from pool_status import live
        return live(args.config or (CONFIG if CONFIG.is_file() else None),
                    getattr(args, "job", None), args.json)
    prefix = args.prefix.expanduser().absolute()
    if args.action == "doctor":
        return doctor(prefix, args.profile or installed(prefix) or "local")
    manage(args.action, prefix, getattr(args, "profile", None), args.dry_run,
           keep_packages=getattr(args, "cli_only", False))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        if "--json" in sys.argv[1:]:
            print(json.dumps({"error": str(exc)}))
            sys.exit(1)
        sys.exit(f"Agent Workflows: {exc}")
    except (KeyboardInterrupt, EOFError):
        sys.exit(130)
