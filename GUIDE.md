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

## Local

Change into an existing trusted Git project with a commit. Choose an
unused alias in place of `ada` if someone else is using it.

```sh
agent-handoff HEAD HEAD
agent-coordination ada
agent-coordination ada --leave
```

The preview should report `clean`. The check-in creates a local SQLite
board in Git's common directory. The last command withdraws Ada.

In two linked worktrees, use a different alias in each. Check in again
after editing tracked files. Before integration, use the names of the
actual source and target branches. For example, if Ben is proposing
`feature` for `main`, run this from Ben's checkout.

```sh
agent-coordination ben | agent-handoff feature main --peers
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
agent-handoff feature main --expect "$source" "$target" "$tree"
```

A stale result (exit 3) calls for a fresh review and test. A clean
preview does not merge anything. Withdraw Ben with `agent-coordination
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

Use `python3 setup.py demo pipeline` with Docker Compose and Python 3.11+
to test the connection between all three projects. It replays the demo's
Git history in a temporary directory. The first job should fail two tests.
The second should pass. After the conflict is resolved, a third job
must pass for the new source commit. A final `--expect` check ties the
result to both commits and the combined tree.

With the `distributed` profile installed, try a local render.

```sh
htcondor-agent render --pool lab --cpus 1 --memory 256 --disk 32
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
the commands on PATH or give it their full paths. The optional
[setup skill](skills/agent-workflows/SKILL.md) is for managing the toolkit.
The generated project guidance describes everyday use.

For automated check-ins use the [shared board documentation](https://github.com/xangma/agent-coordination).
For job notifications use [completion delivery](https://github.com/xangma/htcondor-agent#3-connect-a-coding-agent-optional).
Install does not configure either service. Remove any manually added
hooks or PATH entries separately when you stop using the tools.
