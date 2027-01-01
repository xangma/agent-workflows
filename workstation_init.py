"""Create reviewable worker or client settings. Never contact or change a scheduler."""
import json
import os
from pathlib import Path
import re
import shlex
import socket
import sys
from urllib.parse import urlsplit


PRESETS = {
    "gaming": "Gaming PC. Pause batch jobs during games and desktop use.",
    "inference": "Model server. Keep the GPU for inference and limit background CPU jobs.",
    "batch": "Dedicated worker. Allow batch jobs whenever the site permits.",
    "client": "Client only. Connect status and explain to an existing pool.",
}
DEFAULT_GAMES = ("streaming_client", "streamingclient", "steamstreamingclient")
GPU_MODES = ("reserved", "shared", "dedicated")


def add_parser(commands):
    parser = commands.add_parser("init", help="choose gaming, inference or batch priorities",
                                 description=__doc__, allow_abbrev=False)
    parser.add_argument("--preset", choices=PRESETS, help="omit for guided setup in a terminal")
    parser.add_argument("--output-dir", type=Path, help="directory for this machine's settings")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="preview without prompts or writes")
    mode.add_argument("--yes", action="store_true", help="create missing files without prompting")
    parser.add_argument("--json", action="store_true", help="non-interactive preview, add --yes to save")
    worker = parser.add_argument_group("worker")
    worker.add_argument("--pool", help="pool label (default lab)")
    worker.add_argument("--name", help="unique worker label (default short hostname)")
    worker.add_argument("--max-cpus", type=int, help="CPUs per agent job, 0 for site limit")
    worker.add_argument("--gpu", choices=GPU_MODES, help="reserved by default, dedicated only for batch")
    worker.add_argument("--idle-seconds", type=int, help="wait after input (default 300)")
    worker.add_argument("--cooldown-seconds", type=int, help="wait after gaming (default 60)")
    worker.add_argument("--game", action="append", help="extra executable name, repeat for more")
    gpu = parser.add_argument_group("shared GPU with a managed inference gateway and desktop heartbeat")
    gpu.add_argument("--server", help="trusted HTTP(S) gateway origin without credentials")
    gpu.add_argument("--model", help="exact model ID")
    gpu.add_argument("--cold-mib", type=int, help="measured cold model footprint in MiB")
    gpu.add_argument("--state", help="absolute path of the scheduler's reservation ledger")
    gpu.add_argument("--device", help="one full NVIDIA GPU UUID (default auto)")
    client = parser.add_argument_group("client")
    client.add_argument("--launcher", help="absolute path to a trusted stdio MCP executable")
    client.add_argument("--client", choices=("codex", "claude", "gemini", "antigravity"),
                        help="client label (default codex), automatic resume stays off")


def prompt(question, default=None, choices=(), minimum=None):
    hint = f" [{default}]" if default not in (None, "") else ""
    while True:
        value = input(question + hint + " ").strip() or default
        if choices:
            if choices == ("yes", "no"):
                value = {"y": "yes", "n": "no"}.get(value.lower(), value.lower())
            if value in choices:
                return value
            if str(value).isdecimal() and 1 <= int(value) <= len(choices):
                return tuple(choices)[int(value) - 1]
            print("Choose " + ", ".join(choices) + ".")
        elif minimum is not None:
            if str(value).isdecimal() and int(value) >= minimum:
                return int(value)
            print(f"Enter a whole number of at least {minimum}.")
        elif value is not None:
            return value


def hostname():
    raw = socket.gethostname().split(".")[0]
    return re.sub("[^A-Za-z0-9_-]", "-", raw).lstrip("-_")[:63] or "worker"


def wizard(args):
    print("Set up Agent Workflows on this machine\n")
    if not args.preset:
        for index, (key, description) in enumerate(PRESETS.items(), 1):
            print(f"  {index}  {key:<10} {description}")
        args.preset = prompt("Choose a number or preset", "gaming", PRESETS)
    if args.preset == "client":
        print("Use an existing launcher. Setup will never run it.")
        args.launcher = args.launcher or prompt("Absolute path to the MCP launcher")
        args.client = args.client or prompt("Agent (codex/claude/gemini/antigravity)", "codex",
                                            ("codex", "claude", "gemini", "antigravity"))
        return
    args.pool = args.pool or prompt("Pool label", "lab")
    args.name = args.name or prompt("Unique name for this worker", hostname())
    if args.gpu is None:
        alternative = "dedicated" if args.preset == "batch" else "shared"
        print("Reserved keeps the GPU off limits to agent jobs.")
        if alternative == "shared":
            print("Shared needs a managed gateway, reservation ledger and fresh desktop monitor.")
        else:
            print("Dedicated gives batch jobs GPU access without checking for games or inference.")
        args.gpu = prompt(f"GPU use (reserved/{alternative})", "reserved", ("reserved", alternative))
    if args.preset == "gaming" or args.gpu == "shared":
        if args.game is None:
            names = prompt("Extra game executable names, comma separated (Enter to skip)", "")
            args.game = [s.strip() for s in names.split(",") if s.strip()]
        if args.idle_seconds is None:
            args.idle_seconds = prompt("Seconds of idle time after input", 300, minimum=1)
        if args.cooldown_seconds is None:
            args.cooldown_seconds = prompt("Seconds to wait after a game closes", 60, minimum=0)
    if args.gpu == "shared":
        args.server = args.server or prompt("Trusted gateway origin", "http://127.0.0.1:8001")
        args.model = args.model or prompt("Exact model ID")
        if args.cold_mib is None:
            args.cold_mib = prompt("Measured cold model footprint in MiB", minimum=1)
        args.state = args.state or prompt("Absolute path to the scheduler's GPU ledger")
        args.device = args.device or prompt("NVIDIA GPU UUID", "auto")
    if args.max_cpus is None:
        args.max_cpus = prompt("CPU limit per agent job (0 uses site limit)",
                               1 if args.preset == "inference" else 0, minimum=0)


def text(value):
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError("Use a nonempty value without control characters.")
    return value


def toml(fields):
    return "".join(f"{key} = {json.dumps(value, ensure_ascii=False)}\n" for key, value in fields.items())


def gpu_fields(args):
    from htcondor_agent import inference, telemetry
    if not all((args.server, args.model, args.state)) or args.cold_mib is None or args.cold_mib < 1:
        raise ValueError("Shared GPU needs --server, --model, --cold-mib (positive) and --state.")
    try:
        origin = urlsplit(text(args.server))
        if any(c.isspace() for c in args.server) or origin.port == 0:
            raise ValueError
        inference.Server(args.server, text(args.model))
    except ValueError:
        raise ValueError("Use an HTTP(S) origin without credentials or paths and a model ID.") from None
    device = args.device if args.device is not None else "auto"
    if device != "auto" and not telemetry.UUID.fullmatch(device):
        raise ValueError("Use auto or a full NVIDIA GPU UUID.")
    state = Path(text(args.state)).expanduser()
    if not state.is_absolute() or state.is_dir():
        raise ValueError("--state must name the scheduler's ledger file with an absolute path.")
    return dict(server=args.server, model=args.model, cold_mib=args.cold_mib,
                device=device, state=str(state))


def reject(args, names):
    for key in names:
        if getattr(args, key) is not None:
            raise ValueError(f"--{key.replace('_', '-')} does not apply to this selection.")


def client_plan(args, directory):
    reject(args, ("pool", "name", "game", "gpu", "max_cpus", "idle_seconds", "cooldown_seconds",
                  "server", "model", "device", "cold_mib", "state"))
    if not args.launcher:
        raise ValueError("Supply --launcher with a trusted stdio MCP executable.")
    launcher = Path(text(args.launcher)).expanduser()
    if not launcher.is_absolute() or not launcher.is_file() or not os.access(launcher, os.X_OK):
        raise ValueError("Use the absolute path of an existing executable MCP launcher.")
    path = directory / "config.toml"
    config = dict(profile="workstation", server="htcondor", clients=[args.client or "codex"],
                  allow_resume=False, command=[str(launcher)])
    flag = " --config " + shlex.quote(str(path)) if args.output_dir else ""
    return {"config.toml": toml(config)}, [
        f"Use {launcher} for the HTCondor client. Automatic resume is off.",
        "No worker or hooks will be installed.",
    ], ["agent-workflows status" + flag]


def worker_plan(args, directory, pool_cli):
    from htcondor_agent import submit, workstation
    reject(args, ("client", "launcher"))
    pool = submit.label(args.pool if args.pool is not None else "lab")
    mode = args.gpu or "reserved"
    if mode == "dedicated" and args.preset != "batch":
        raise ValueError("Only a dedicated batch worker can use --gpu dedicated.")
    if args.preset == "batch" and mode == "shared":
        raise ValueError("Use the inference or gaming preset for managed GPU sharing.")
    if mode != "shared":
        reject(args, ("server", "model", "device", "cold_mib", "state"))
    cap = args.max_cpus if args.max_cpus is not None else int(args.preset == "inference")
    if not 0 <= cap <= 2147483647:
        raise ValueError("Use a nonnegative CPU limit up to 2147483647.")
    files = {}
    notes = [f"Worker {args.name} in pool {pool}"]
    steps = []
    guarded = args.preset == "gaming" or mode == "shared"
    if guarded:
        idle = args.idle_seconds if args.idle_seconds is not None else 300
        cooldown = args.cooldown_seconds if args.cooldown_seconds is not None else 60
        if idle < 1 or cooldown < 0:
            raise ValueError("Idle seconds must be positive and cooldown seconds nonnegative.")
        games = list(DEFAULT_GAMES)
        for game in args.game or ():
            if "/" in text(game) or "\\" in game:
                raise ValueError("Specify a game executable name without its path.")
            if game not in games:
                games.append(game)
        fields = dict(pool=pool, name=args.name, activity="activity.json", idle_seconds=idle,
                      cooldown_seconds=cooldown, games=games)
        gpu = gpu_fields(args) if mode == "shared" else None
        path = directory / "worker.toml"
        if gpu and Path(gpu["state"]).resolve() in {
                path, directory / "activity.json", directory / "startd.cfg"}:
            raise ValueError("Keep the GPU ledger separate from worker files and desktop activity.")
        profile = workstation.Profile(path=path, gpu=gpu, **fields)
        files[path.name] = toml(fields) + ("\n[gpu]\n" + toml(gpu) if gpu else "")
        snippet = workstation.config(profile, pool_cli)
        notes.extend([
            f"Wait for {idle}s without input and {cooldown}s after gaming. Timers may overlap.",
            "Watch " + ", ".join(games) + ". Missing desktop data blocks new agent jobs.",
            "Desktop use pauses ordinary jobs and requests eviction of restartable jobs.",
        ])
        steps.extend(["Run in the desktop session and leave running",
                      "agent-workflows pool workstation follow " + shlex.quote(str(path)),
                      "Verify the heartbeat in another terminal",
                      "agent-workflows pool workstation inspect " + shlex.quote(str(path))])
    else:
        reject(args, ("game", "idle_seconds", "cooldown_seconds"))
        snippet = submit.worker(pool, args.name, mode == "dedicated")
        notes.append("Dedicated host. Site policy controls availability. No desktop or game checks.")
    if mode == "shared":
        notes.extend([f"Share {gpu['device']} with {gpu['model']} at {gpu['server']}.",
                      f"Cold model budget {gpu['cold_mib']} MiB. Read reservations from {gpu['state']}.",
                      "Defer new GPU jobs during inference activity, reservations or stale readings.",
                      "Existing jobs can retain VRAM. A separate controller handles checkpoints."])
        steps.insert(0, "Verify one NVIDIA GPU, the admission gateway and a fresh scheduler ledger.")
    elif mode == "reserved":
        notes.append("Keep GPUs unavailable to agent jobs. CPU jobs can run.")
    else:
        notes.append("Allow dedicated GPU batch jobs without inference checks. Verify GPU discovery.")
    notes.append(f"Limit each agent job to {cap} CPU{'s' if cap != 1 else ''}." if cap
                 else "Use the site's CPU limits.")
    if args.preset == "inference" and cap:
        notes.append("Multiple CPU jobs may run at once.")

    # Preserve the site's START rule and the upstream desktop/GPU guard. Restrict
    # only opted-in jobs. Publish the chosen limits for status and explain.
    conditions = []
    if cap:
        conditions.append(f"(isInteger(TARGET.RequestCpus) && TARGET.RequestCpus <= {cap})")
    if mode == "reserved":
        conditions.append("(TARGET.RequestGPUs =?= 0)")
    lines = snippet.splitlines()
    if conditions:
        guard = " && ((TARGET.AgentPoolJob =!= True) || (" + " && ".join(conditions) + "))"
        if not guarded:
            lines.append("START = ($(START))")
        index = next(i for i, line in enumerate(lines) if line.startswith("START = "))
        lines[index] += guard
    fields_index = next(i for i, line in enumerate(lines) if line.startswith("STARTD_ATTRS = "))
    lines[fields_index] += ", AgentPreset, AgentGPUMode, AgentMaxJobCpus"
    lines.extend([f'AgentPreset = "{args.preset}"', f'AgentGPUMode = "{mode}"',
                  f"AgentMaxJobCpus = {cap}"])
    files["startd.cfg"] = "\n".join(lines) + "\n"
    steps.extend([f"Review {directory / 'startd.cfg'} with your pool operator.",
                  "Load once after the site's execute policy and reload using the site's procedure.",
                  "Check agent-workflows status on a configured client."])
    return files, notes, steps


def plan(args, config, pool_cli):
    if args.preset == "client":
        from htcondor_agent.client import DEFAULT_CONFIG
        if args.output_dir is None and not config.exists() and DEFAULT_CONFIG.is_file():
            raise ValueError("A legacy client is configured. Choose a new --output-dir to keep using it.")
        directory = args.output_dir or config.parent
    else:
        from htcondor_agent import submit
        args.name = submit.label(args.name if args.name is not None else hostname())
        directory = args.output_dir or config.parent / "workers" / args.name
    directory = directory.expanduser().absolute()
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise ValueError("Use a real settings directory outside the managed installation.")
    directory = directory.resolve()
    if directory.is_relative_to(pool_cli.parent.parent.resolve()):
        raise ValueError("Keep settings outside the managed installation.")
    files, notes, steps = (client_plan(args, directory) if args.preset == "client" else
                            worker_plan(args, directory, pool_cli))
    return directory, files, notes, steps


def pending(directory, files):
    missing = {}
    for name, contents in files.items():
        path = directory / name
        if path.is_symlink() or (path.exists() and (not path.is_file()
                                                    or path.read_bytes() != contents.encode())):
            raise ValueError(f"Preserving existing {path}. Choose a new --output-dir for comparison.")
        if not path.exists():
            missing[name] = contents
    return missing


def save(directory, missing):
    # Never replace an existing file, even if another setup ran since preview.
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    created = {}
    try:
        for name, contents in missing.items():
            path = directory / name
            with path.open("xb") as stream:
                created[path] = os.fstat(stream.fileno())
                path.chmod(0o600)
                stream.write(contents.encode())
            if name == "worker.toml":
                from htcondor_agent.workstation import Profile
                Profile.load(path)
            elif name == "config.toml":
                from htcondor_agent.client import Config
                Config.load(path)
    except BaseException:
        for path, identity in created.items():
            if (path.is_file() and not path.is_symlink() and os.path.samestat(path.stat(), identity)
                    and path.read_bytes() == missing[path.name].encode()):
                path.unlink()
        raise


def run(args, config, pool_cli):
    interactive = sys.stdin.isatty() and not (args.yes or args.json or args.dry_run)
    if interactive:
        wizard(args)
    if not args.preset:
        if args.yes or not (args.json or args.dry_run):
            raise ValueError("Select --preset gaming, inference, batch or client. Try --preset gaming --dry-run.")
        args.preset = "gaming"
    directory, files, notes, steps = plan(args, config, pool_cli)
    conflict = None
    try:
        missing = pending(directory, files)
    except ValueError as exc:
        if args.yes:
            raise
        conflict = str(exc)
        missing = {}
    paths = [str(directory / name) for name in files]
    if not args.json:
        print(f"\n{args.preset.capitalize()} setup")
        for line in notes:
            print("  " + line)
        for path in paths:
            print("  " + path)
    if conflict:
        outcome = "preview"
    elif not missing:
        outcome = "unchanged"
    elif args.yes or (interactive and prompt("Save these settings? (yes/no)", "no", ("yes", "no")) == "yes"):
        save(directory, missing)
        outcome = "created"
    else:
        outcome = "preview"
    if args.json:
        print(json.dumps(dict(preset=args.preset, outcome=outcome, directory=str(directory),
                              files=files, summary=notes, next_steps=steps, activated=False,
                              conflict=conflict)))
    else:
        if conflict:
            print("\n" + conflict)
            return
        if outcome == "preview":
            print("\nPreview only. No files written. Run init again to save.")
        elif outcome == "unchanged":
            print("\nThese settings are already saved.")
        else:
            print("\nSaved. No services were changed.")
        print("\nNext steps after review")
        for line in steps:
            print("  " + line)
