"""Try or install Agent Workflows. This is a standalone CLI, not a pip project."""
import argparse
import hashlib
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
DEMOS = ("local", "shared", "completion", *COMPOSE, "pipeline")


def read_package(name):
    spec = PACKAGES[name]
    asset = ROOT / "packages" / (spec["root"] + ".zip")
    if asset.is_file():
        data = asset.read_bytes()
    else:
        print("Downloading", spec["url"], flush=True)
        with urllib.request.urlopen(spec["url"], timeout=45) as response:
            data = response.read(16 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != spec["sha256"]:
        raise ValueError(f"SHA-256 mismatch for {name}. Check the release and try a fresh bundle.")
    return data


def unpack(name, parent):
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
    print(f"Agent Workflows {MANIFEST['version']}  |  Python {sys.version.split()[0]}")
    print("Installed:", installed(prefix) or "none", "at", prefix)
    for label, commands in [("Agent commands", ("codex", "claude", "gemini", "agy")),
                            ("Optional tools", ("ssh", "condor_submit", "condor_status",
                                                "nvidia-smi", "rocm-smi"))]:
        print(label + " on PATH:", ", ".join(c for c in commands if shutil.which(c)) or "none")
    print("Docker Compose:", "available" if has_compose() else "missing (optional)")
    prerequisites(PROFILES[profile])
    print("Ready for", profile, "installation. No hosts, GPUs or accounts were queried.")


def demo(which, replay=None):
    pipeline = which == "pipeline"
    worktrees = which in ("local", "shared")
    name = "worktrees" if worktrees else "pool"
    if replay and (not pipeline or replay.exists()):
        raise ValueError("Use --replay with pipeline and a new HTML filename.")
    if which in COMPOSE or pipeline:
        if not has_compose():
            raise ValueError("Install Docker Compose or use 'python3 setup.py demo completion'.")
        cmd = ["docker", "compose", "-f", "compose.yaml"]
        if pipeline:
            prerequisites(PROFILES["distributed"])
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
        subprocess.run(cmd, cwd=src, env=env, check=True)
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
        lines.append("Use `agent-coordination ALIAS` in each linked Git worktree.")
    else:
        lines.extend([
            "Use `agent-coordination ALIAS` for linked Git worktrees.",
            "For a configured board across clones, add `--shared --machine MACHINE",
            "--token-file PATH`. Keep the key private. Never print it.",
        ])
    lines.extend([
        "Use unique aliases. Check in again after editing tracked files. Act on",
        "overlap notices as advice. Withdraw with the same command plus `--leave`.",
        "",
        "Run `agent-handoff SOURCE TARGET`. Stop on conflict or unknown status.",
        "Test the combined tree. Record both commit IDs, tree ID, command and",
        "result. Recheck with `agent-handoff SOURCE TARGET --expect SOURCE_ID",
        "TARGET_ID TREE_ID`. Retest if stale. A pass grants no merge permission.",
    ])
    if "pool" in PROFILES[profile]:
        lines.extend([
            "", "For authorised batch work, use `htcondor-agent render` with site",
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


def prepare(stage, prefix, profile):
    (stage / "bin").mkdir()
    for name in PROFILES[profile]:
        src = unpack(name, stage)
        for command, script in PACKAGES[name]["commands"].items():
            subprocess.run([sys.executable, "-EsB", str(src / script), "--help"],
                           stdout=subprocess.DEVNULL, check=True)
            launcher(stage / "bin", command, prefix / name / script)
    for doc in ("GUIDE.md", "manifest.json", "LICENSE"):
        shutil.copyfile(ROOT / doc, stage / doc)
    skill = Path("skills/agent-workflows/SKILL.md")
    (stage / skill).parent.mkdir(parents=True)
    shutil.copyfile(ROOT / skill, stage / skill)
    (stage / "AGENTS.md").write_text(instructions(profile), encoding="utf-8")
    saved = dict(product="agent-workflows", version=MANIFEST["version"],
                 profile=profile, files=inventory(stage))
    (stage / RECEIPT).write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")


def manage(action, prefix, profile, dry_run):
    old = installed(prefix)
    if action == "install" and old:
        raise ValueError("Already installed. Use upgrade to refresh or change profiles.")
    if action != "install" and not old:
        raise ValueError(f"No installation at {prefix}")
    profile = profile or old or "local"
    print(f"{action.capitalize()} {profile} at {prefix}")
    if action != "uninstall":
        prerequisites(PROFILES[profile])
        for name in PROFILES[profile]:
            print(" ", name, PACKAGES[name]["version"], *PACKAGES[name]["commands"])
        print("Next steps in GUIDE.md. No shell, agent, Git or service settings change.")
    if dry_run:
        print("Dry run. No downloads or writes.")
        return
    prefix.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=prefix.parent, prefix=".agent-workflows-") as tmp:
        stage = Path(tmp) / "new"
        if action != "uninstall":
            stage.mkdir()
            prepare(stage, prefix, profile)
        if installed(prefix) != old:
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
        which = input("Choose pipeline, pool, desktop or gpu [pipeline] ").strip() or "pipeline"
        if which in COMPOSE or which == "pipeline":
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action")
    example = sub.add_parser("demo", help="run a disposable example")
    example.add_argument("which", nargs="?", default="local", choices=DEMOS)
    example.add_argument("--replay", type=Path, help="save a successful pipeline as a new HTML file")
    for action, help_text in [("doctor", "check local prerequisites"),
                              ("install", "install into a new user directory"),
                              ("upgrade", "apply this release, keeping the profile by default"),
                              ("uninstall", "remove an unchanged managed installation")]:
        command = sub.add_parser(action, help=help_text)
        command.add_argument("--prefix", type=Path, default=PREFIX)
        if action != "uninstall":
            command.add_argument("--profile", choices=PROFILES)
        if action != "doctor":
            command.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not args.action:
        return menu() if sys.stdin.isatty() else parser.print_help()
    if args.action == "demo":
        return demo(args.which, args.replay)
    prefix = args.prefix.expanduser().absolute()
    if args.action == "doctor":
        return doctor(prefix, args.profile or installed(prefix) or "local")
    manage(args.action, prefix, getattr(args, "profile", None), args.dry_run)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        sys.exit(f"Agent Workflows: {exc}")
    except (KeyboardInterrupt, EOFError):
        sys.exit(130)
