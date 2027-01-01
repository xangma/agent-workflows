# From the demo to your project

Use the setup commands from the [Agent Workflows](https://github.com/xangma/agent-workflows)
checkout or extracted release. The examples below use a POSIX terminal.
On Windows use `py -3` in place of `python3` and the PowerShell PATH line
printed by setup. All profiles use the Python interpreter that ran setup.

| Your project | Profile | Try before installing |
| --- | --- | --- |
| One clone, multiple worktrees | [local](#local) | `python3 setup.py demo` |
| Separate clones, including across machines | [shared](#shared) | `python3 setup.py demo shared` |
| Batch jobs with completion receipts | [distributed](#distributed) | `python3 setup.py demo completion` |
| Batch work alongside inference | [gpu](#gpu) | `python3 setup.py demo gpu` (Docker, simulated GPU) |

The last two profiles require Python 3.11+. Replace `local` below with
your choice. Use `upgrade` in place of `install` for an existing kit.
Repeat any custom `--prefix PATH` on each management command.

```sh
python3 setup.py doctor --profile local
python3 setup.py install --profile local --dry-run
```

If the plan looks right, repeat the second command without `--dry-run`.
Paste the printed PATH line into the current terminal. On macOS and Linux
the default is

```sh
export PATH="$HOME/.local/share/agent-workflows/bin:$PATH"
```

Setup installs one launcher, `agent-workflows`. Use `agent-workflows --help`
to see the commands. Use `agent-workflows handoff --help` or the equivalent
for any subcommand to see its options.

### Moving from standalone commands

Upgrade replaces the launchers inside the managed `bin` directory. In scripts,
hooks or examples from the component repositories, replace the command name
and keep its arguments.

| Previous launcher | New invocation |
| --- | --- |
| `agent-handoff` | `agent-workflows handoff` |
| `agent-coordination` | `agent-workflows coordination` |
| `htcondor-agent` | `agent-workflows pool` |

Run `python3 setup.py upgrade --cli-only --dry-run` to preview replacing
the CLI and guides while keeping the current component versions. This is
useful for services that verify the installed package hashes. Use a normal
upgrade to refresh those packages too. Review separately installed commands
and hooks yourself. Setup only manages files inside the chosen prefix.

## Local

Change into an existing trusted Git project with a commit. Choose an
unused alias in place of `ada` if someone else is using it.

```sh
agent-workflows handoff HEAD HEAD
agent-workflows coordination ada
agent-workflows coordination ada --leave
```

The preview should report `clean`. The check-in creates a local SQLite
board in Git's common directory. The last command withdraws Ada.

In two linked worktrees, use a different alias in each. Check in again
after editing tracked files. Before integration, use the names of the
actual source and target branches. For example, if Ben is proposing
`feature` for `main`, run this from Ben's checkout.

```sh
agent-workflows coordination ben | agent-workflows handoff feature main --peers
```

Check `status` first. Stop on conflict (exit 1) or unknown (2).
Review `overlap` and `coordination`. A missing peer
or a clean preview cannot tell you whether the tests pass. A tree ID
identifies the combined files. The [pipeline example](https://github.com/xangma/agent-workflows/blob/main/pipeline.py)
reads the two test inputs directly from that tree with `git cat-file`.

Test those combined files. Keep the full `source`, `target` and `tree`
IDs with the command and result. In a POSIX shell, assign the saved IDs
to variables with those names. Immediately before an authorised
integration, recheck the current branch names against the saved IDs.

```sh
agent-workflows handoff feature main --expect "$source" "$target" "$tree"
```

A stale result (exit 3) calls for a fresh review and test. A clean
preview does not merge anything. Withdraw Ben with `agent-workflows coordination
ben --leave` when finished. See [Agent Handoff](https://github.com/xangma/agent-handoff#check-a-handoff)
for JSON fields and exit codes.

## Shared

First try `python3 setup.py demo shared`. Two independent clones share a
temporary loopback board. No other machine is needed.

For actual use, select `shared` on each machine. The commands
are the same as local, with shared-board instructions in `AGENTS.md`.
Follow the [two-machine guide](https://github.com/xangma/agent-coordination#connect-two-machines)
to start one board, transfer its token privately and forward it over SSH.
Use matching project remotes, distinct machine labels and unique aliases.
Verify that each clone sees the other before adding hooks. Keep the board
on loopback. To stop, withdraw both aliases, close the tunnel and stop the
board. Its entries live in memory.

## Distributed

### Configure a machine

Use the installed `agent-workflows init` on each machine. Choose a role
and review the proposed policy. Press Enter at the final prompt to cancel.
Only `distributed` and `gpu` include the pool tools. The same wizard works
in both profiles. You need an existing authenticated HTCondor pool for live use.

| Preset | Choose this for | Desktop protection | Default GPU and CPU policy |
| --- | --- | --- | --- |
| `gaming` | A PC you also use interactively | Wait 300 seconds after input and 60 seconds after a game closes | Reserve the GPU. Site CPU limits apply. |
| `inference` | A dedicated model server | Off by default. Required with shared GPU mode. | Reserve the GPU. One CPU per agent job. |
| `batch` | A dedicated compute worker | Off | Reserve the GPU unless explicitly dedicated to batch. Site CPU limits apply. |
| `client` | The machine where you monitor work | No worker installed | Use an existing stdio MCP launcher. |

These settings govern **where agent jobs can start**. Queue ordering
and the site's existing restrictions remain in effect. Limits apply to
jobs marked `AgentPoolJob = true`. The CPU cap applies per job, so
several jobs can run at once. Set `--max-cpus 0` to keep the site's limit.
Choose `gaming` for a machine where desktop activity should take priority.

**Preview and save.** Use one pool label across workers and a different
name on each. These examples show the plan without writing files.

```sh
agent-workflows init --preset gaming --pool home --name desk --game game.exe \
  --idle-seconds 300 --cooldown-seconds 90 --max-cpus 4 --dry-run
agent-workflows init --preset inference --pool home --name models --dry-run
agent-workflows init --preset batch --pool home --name compute --gpu dedicated --dry-run
```

Repeat `--game` for each exact executable name. Omit `--dry-run` in a
terminal to answer questions or replace it with `--yes` to save exactly
the specified settings and defaults. `--json` gives agents a non-interactive
preview including the generated files. Check `conflict` before saving with
`--json --yes`. Identical files are reused. Different files and symlinks
are preserved. Use `--output-dir PATH` for a new location. Keep worker
files at stable paths without spaces, outside the managed installation.

**Enable a worker.** Setup saves `startd.cfg` under
`~/.config/agent-workflows/workers/NAME/`. If desktop activity is required
it also saves `worker.toml`. The wizard leaves live services alone.

1. For a monitored desktop, run the printed `agent-workflows pool workstation
   follow PATH/worker.toml` command in the logged-in session. Leave it running.
   In a second terminal run `agent-workflows pool workstation inspect PATH/worker.toml`.
   Check that the desktop reason changes with activity. Missing or stale
   readings block new agent jobs. Linux X11 needs `xprintidle`. Wayland
   needs a trusted session monitor. The portable templates target Linux
   execute points. See [collector and service permissions](https://github.com/xangma/htcondor-agent/blob/main/docs/workstations.md#configure-an-idle-aware-workstation)
   for Windows and macOS bridges and the heartbeat format.
2. Have the pool operator review the generated snippet and the Python,
   profile and heartbeat paths. The execution service needs access to them.
   Include the snippet once after the existing execute point policy and
   reload using the site's procedure. Regenerate if paths change.
3. On a configured client, run `agent-workflows status`. Look for the
   preset, GPU mode and any per-job CPU cap. Check a waiting job with
   `agent-workflows explain CLUSTER.PROC`. To undo a deployment, let
   suspended jobs resume, restore the previous worker configuration and
   reload before stopping the collector.

**Share one GPU with a model.** The default `reserved` mode keeps agent
jobs off the GPU. Choose `shared` on a gaming or inference machine only
with a fresh desktop heartbeat, a single NVIDIA device, a managed gateway
and a trusted [scheduler ledger](https://github.com/xangma/htcondor-agent/blob/main/docs/gpu.md#read-a-real-gpu-and-check-a-managed-inference-server).
Use the model's measured cold footprint. This example previews a configuration.

```sh
agent-workflows init --preset inference --name models --pool home --gpu shared \
  --server http://127.0.0.1:8001 --model chat --cold-mib 12288 \
  --state /run/pool/ledger.json --json
```

Setup never probes the model or invents an activity record. New GPU work
waits for idle desktop and inference readings, current reservations and
sufficient VRAM. An idle model can remain loaded. A headless server without
a trusted activity source should use `reserved`. Only choose `--gpu dedicated`
on a batch worker where no desktop or inference protection is needed.
See [which workload takes priority](#which-workload-takes-priority) for
running jobs and checkpoints.

### See why a job waits

Try `python3 setup.py demo status` with Python 3.11+ and Docker Compose.
After installation, `agent-workflows demo status` does the same thing. Two
fixed jobs compete for one CPU inside a disposable pool. The demo shows
the first job running, the second waiting and the second taking the CPU.
It checks both exits and both output streams before reporting `PASS`.
It ignores the live connection settings. Add `--json` for both snapshots
and the verified results in one document. Build progress goes to stderr.

### Read your own pool

Use the `distributed` or `gpu` profile. Get the trusted stdio MCP command
from your HTCondor operator. For a single executable, use the wizard.

```sh
agent-workflows init --preset client --launcher /absolute/path/to/your-mcp-launcher --dry-run
```

Replace `--dry-run` with `--yes` after reviewing the path. This creates
only the client connection. Automatic resume stays off. For a command
with arguments, use the manual configuration below or supply a trusted
launcher script. The server must support `query_pool` and
`query_jobs`. For manual setup, save a private `~/.config/agent-workflows/config.toml`,
replacing the example executable with the absolute path to your own.
The command runs as your user. Keep authentication outside the project.

```toml
profile = "lab"
server = "htcondor"
clients = ["codex"]
allow_resume = false
command = ["/absolute/path/to/your-mcp-launcher"]
```

```sh
agent-workflows status
agent-workflows explain 42.0
agent-workflows status --json
```

Use an ID from your own queue. Both commands support `--config PATH` and
`--json`. The older `~/.config/htcondor-agent/config.toml` works when
there is no unified config. `agent-workflows pool status` still reads
local completion receipts. It does not query machines.

- **Running** shows the assigned slot and requested resources. The host
  comes from the scheduler. Current telemetry cannot reconstruct the
  original placement decision.
- **Waiting** shows the scheduler's requirements matches if
  `analyze_job_match` is available. An idle parent slot can have zero CPUs
  left after it lends its CPU to a running child. A match alone cannot
  establish that a slot can start work. Capacity and policy observations
  are clues from the current ads. Job priority and local rules can also
  delay dispatch.
- **Machines** group slot ads by host. The totals count child capacity
  once. GPU units are scheduler resources. Several can share one card.
  The batch limit is a per-slot peak request, in MiB. Desktop readings
  expire after 20 seconds and GPU readings after 30. An inference plan
  describes a possible action. Separate activity fields can show an
  active, reserved or queued inference request.
- **Scope** is the current queue. Status omits removed and completed jobs.
  It requests up to 200 slots and 200 jobs, flags partial results and
  asks for detailed matches on the first five waiting jobs. Use `explain`
  to focus on another job. It cannot retrieve a job that left the queue.
  These reads never submit, release, remove or resume work.

Workers using the public `Agent*` ClassAds need no mapping. If a site
publishes different names, use an optional `config.status.toml` beside
`config.toml`. For `--config lab.toml` use `lab.status.toml`. Map only
equivalent units and meanings. Values are attribute names.

```toml
[attributes]
AgentGPUChecked = "SiteGPUEpochSeconds"
AgentBatchLimitMiB = "SiteMaxBatchMiB"
AgentPeakVRAMMiB = "SiteJobPeakMiB"
InferenceChecked = "SiteInferenceEpochSeconds"
InferenceKnown = "SiteInferenceKnown"
InferenceInFlight = "SiteActiveRequests"
InferenceQueued = "SiteWaitingRequests"
InferenceLeases = "SiteInferenceLeases"
```

### Test a combined Git tree

Use `python3 setup.py demo pipeline` with Docker Compose and Python 3.11+
to test the connection between all three projects. It replays the demo's
Git history in a temporary directory. The first job should fail two tests.
The second should pass. After the conflict is resolved, a third job
must pass for the new source commit. A final `--expect` check ties the
result to both commits and the combined tree.

With the `distributed` profile installed, try a local render.

```sh
agent-workflows pool render --pool lab --cpus 1 --memory 256 --disk 32
```

This prints a submit description for `run.sh`. Use your operator's actual
labels, approved access point and workload limits for real jobs. The
[pool guide](https://github.com/xangma/htcondor-agent#1-label-the-workstations)
covers setup. Follow the [agent instructions](https://github.com/xangma/htcondor-agent/blob/main/agent-guide.md)
for staging and result checks. Record the job ID with the candidate IDs.
Use passive receipts first. Only enable automatic resume by explicit choice.

## GPU

Try `python3 setup.py demo gpu`. Docker runs jobs on the CPU with simulated
GPU and inference readings. Watch the batch job checkpoint, wait for the
model and resume. The `gpu` profile installs the distributed commands with
additional guidance for sharing. It does not install a driver or an
inference server. Use the [GPU guide](https://github.com/xangma/htcondor-agent#read-a-real-gpu-and-check-a-managed-inference-server)
on an authorised machine. Avoid probes unless a model request is intended.

### Which workload takes priority?

Selecting the `gpu` profile installs guidance and tools. To protect a
real desktop, configure the [workstation policy](https://github.com/xangma/htcondor-agent/blob/main/docs/workstations.md#what-takes-priority),
run the activity collector and apply the reviewed HTCondor configuration.
Gaming and recent desktop input block new agent jobs. On an idle desktop,
the optional inference integration defers new GPU work while inference
is reserved, queued or active. CPU jobs can still run.

Suspending a running job can retain VRAM. Checkpointing a job and freeing
its memory requires both a cooperating job and a controller. The Docker
demo supplies both.
For a local example of desktop protection use `python3 setup.py demo desktop`.

## Connect an agent

Read the **installed** `AGENTS.md` at the path printed by setup. It is
specific to your profile. Copy the relevant text into your existing
project instructions, for example `AGENTS.md`, `CLAUDE.md` or `GEMINI.md`.
Keep the rest of the file intact. Start the client from a shell with
the command on PATH or give it the full path. The optional
[setup skill](skills/agent-workflows/SKILL.md) is for managing the toolkit.
The generated project guidance describes everyday use.

For automated check-ins use the [shared board documentation](https://github.com/xangma/agent-coordination).
For job notifications use [completion delivery](https://github.com/xangma/htcondor-agent#3-connect-a-coding-agent-optional).
Install does not configure either service. Remove any manually added
hooks or PATH entries separately when you stop using the tools.
