# From the demo to your project

Use the setup commands from the [Agent Workflows](https://github.com/xangma/agent-workflows)
checkout or extracted release. The examples below use a POSIX terminal.
On Windows use `py -3` in place of `python3` and the PowerShell PATH line
printed by setup. All profiles use the Python interpreter that ran setup.

## Local

Run `python3 setup.py install`. Paste the printed PATH line into the
current terminal. The default on macOS and Linux is

```sh
export PATH="$HOME/.local/share/agent-workflows/bin:$PATH"
```

In an existing trusted Git project with a commit, run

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

Look at `overlap` and `coordination`. A missing peer or a clean preview
cannot tell you whether the tests pass. Run the tests on the combined
files. Keep `source`, `target` and `tree` with the test result. Immediately
before an authorised integration, use the saved IDs in that order.

```sh
agent-handoff feature main --expect "$source" "$target" "$tree"
```

Stop on conflict (exit 1) or unknown (2). If stale (3), review and retest.
Neither command merges. Read [Agent Handoff](https://github.com/xangma/agent-handoff#check-a-handoff)
for the JSON fields and merge checks.

## Shared

First try `python3 setup.py demo shared`. Two independent clones share a
temporary loopback board. No other machine is needed.

For actual use, install `--profile shared` on each machine. The commands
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

To use a real pool, install `--profile distributed`. Try a local render.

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

## Connect an agent

Copy the relevant text from the installed `AGENTS.md` into your existing
project instructions, for example `AGENTS.md`, `CLAUDE.md` or `GEMINI.md`.
Keep the rest of the file intact. Start the client from a shell with
the commands on PATH or give it their full paths. The optional
[setup skill](skills/agent-workflows/SKILL.md) is for managing the toolkit.
The generated project guidance describes everyday use.

For automated check-ins use the [shared board documentation](https://github.com/xangma/agent-coordination).
For job notifications use [completion delivery](https://github.com/xangma/htcondor-agent#3-connect-a-coding-agent-optional).
Install does not configure either service. Remove any manually added
hooks or PATH entries separately when you stop using the tools.
