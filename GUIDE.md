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
from your HTCondor operator. The server must support `query_pool` and
`query_jobs`. Save a private `~/.config/agent-workflows/config.toml`,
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
