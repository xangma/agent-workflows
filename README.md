# Agent Workflows

Two coding agents edit `shipping.py` in separate working directories of
one Git repository. Ada changes the free shipping threshold. Ben changes
the express fee. Can you combine their edits, and do the passing tests
still cover what you plan to merge?

[Watch the replay](https://xangma.github.io/agent-workflows/) ·
[Try it locally](#quick-start) · [Give it to an agent](#give-it-to-an-agent) ·
[Set up a machine](#set-up-a-machine) · [Use it in your project](GUIDE.md)

![Ada and Ben report an overlap. Agent Handoff previews their combined files. After testing locally or on HTCondor, recheck both commits and the tree before review.](docs/workflow.svg)

| Question | Tool | Evidence |
| --- | --- | --- |
| Who else is editing this file? | [Agent Coordination](https://github.com/xangma/agent-coordination) | Recent check-ins from worktrees or separate clones |
| What would actually merge? | [Agent Handoff](https://github.com/xangma/agent-handoff) | Conflicts or a candidate tree tied to two commits |
| Can I finish my turn while the tests run? | [HTCondor Agent](https://github.com/xangma/htcondor-agent) | A job ID and completion receipt, then outputs to verify |

Use any tool on its own. The first demo gives two scripted agents their
own Git worktrees on one machine. It needs no Docker, GPU, model account
or API key.

## Quick start

Use Python 3.9+ with SQLite and Git supporting `git merge-tree --write-tree
--name-only -z`. On Windows replace `python3` with `py -3`.

```sh
git clone https://github.com/xangma/agent-workflows.git
cd agent-workflows
python3 setup.py doctor
python3 setup.py demo
```

Look for an intentional conflict, a rejected stale result and a final
`PASS`. A later commit can contain the same files as the first one. The
demo shows why the old test result needs checking again. Everything runs
in a temporary Git project. No tools or hooks are installed.

- **Prefer a menu?** Run `python3 setup.py` in an interactive terminal.
- **Working offline?** [Download a release kit](https://github.com/xangma/agent-workflows/releases),
  extract it and run the two Python commands from the extracted folder.
  Use the guide in that kit. Releases through 0.1.0rc2 use separate launchers.
  A clone downloads packages on demand. Both paths check the SHA-256
  hashes in [manifest.json](manifest.json). The two ZIPs in `packages/`
  also contain the component guides and diagrams. Extract copies outside
  the kit to read them offline. Docker needs network access for the first
  image build.
- **Missing a prerequisite?** `doctor` checks local tools. If it reports
  missing Git flags, update Git and check which `git` is on PATH. Python
  3.11+ supports all profiles.

## Give it to an agent

Paste this into an agent with terminal access. It stops at a dry run.

> Open https://github.com/xangma/agent-workflows in a fresh checkout.
> Read `skills/agent-workflows/SKILL.md`. Run `python3 setup.py doctor`
> and `python3 setup.py demo`. Explain the overlap, conflict and stale result
> using the output. Recommend a profile and show its install or upgrade
> dry run. Stop there. Leave my projects, tools and services unchanged.

For daily use, [connect an agent](GUIDE.md#connect-an-agent). To work on
this repository, see [AGENTS.md](AGENTS.md).

## Why is my job waiting?

With Python 3.11+ and Docker Compose, watch two real HTCondor jobs share
one CPU. Run this from the checkout.

```sh
python3 setup.py demo status
```

The first job holds the CPU. The second meets the job requirements and
waits for the CPU to become free. The demo shows both snapshots, verifies
both results and removes its pool. No GPU, model account or live pool is
required. Add `--json` for a machine-readable report.

Install the `distributed` or `gpu` profile and
[connect your pool](GUIDE.md#read-your-own-pool) to use the same display
on your machines.

```sh
agent-workflows status
agent-workflows explain 42.0
agent-workflows demo status --json
```

## Try the whole workflow

To add a real scheduler to the same exercise, use Python 3.11+, Git and
Docker Compose for Linux containers. Run this from the kit directory.

```sh
python3 setup.py demo pipeline
```

1. Ada changes a shipping threshold. Ben changes the express fee.
   Both see an overlap before they commit.
2. The demo replays their Git history on a real, isolated HTCondor pool.
   The baseline fails two tests. The combined candidate passes both.
3. A conflicting edit blocks submission. The fix restores the same files
   under a new commit. Agent Handoff rejects the previous pass.
4. A fresh job passes. The driver checks the completion watch, process
   exit, both input hashes, test counts and the exact Git IDs.

Add `--replay run.html` to save an interactive replay at a new path.
The page includes timings, job numbers and fixed explanations. It works
offline. The demo runs a scripted review of a fixed fixture, never your
own checkout or a model. It uses a temporary scheduler with no host
mounts, published ports or connection to a production pool.

| Other examples | What happens |
| --- | --- |
| `python3 setup.py demo shared` | Two clones use a temporary authenticated board on loopback. |
| `python3 setup.py demo completion` | A simulated scheduler delivers a receipt. Requires Python 3.11+. |
| `python3 setup.py demo pool` | A scripted client exits. A worker recovers the watch and resumes the session in Docker. |
| `python3 setup.py demo desktop` | Simulated desktop activity pauses or requeues real jobs in Docker. |
| `python3 setup.py demo gpu` | Synthetic GPU readings trigger checkpoint and resume in Docker. No GPU required. |

For an optional live model exercise, see [Codex fixing failing tests](https://github.com/xangma/htcondor-agent#let-codex-fix-failing-tests).
That exercise uses your own account and may incur charges.

## Set up a machine

Already have an HTCondor pool? With Python 3.11+ and the Git prerequisites
above, install the pool tools and run the wizard on each machine.

```sh
python3 setup.py install --profile distributed
export PATH="$HOME/.local/share/agent-workflows/bin:$PATH"
agent-workflows init
```

On Windows use the PATH line printed by setup. If you already have the
`distributed` or `gpu` profile, go straight to `agent-workflows init`.
For an existing Git-only installation, use `upgrade --profile distributed`
from the kit first.

| Choose | Default behaviour for agent jobs |
| --- | --- |
| Gaming PC | Wait five minutes after input and one minute after gaming. Pause work when the desktop becomes busy. |
| Inference server | Keep the GPU for the model. Limit background jobs to one CPU each. |
| Batch worker | Use the site's availability and CPU limits. Opt in to a dedicated GPU if desired. |
| Client | Connect `status` and `explain` through your existing MCP launcher. |

Preview without writing anything with `agent-workflows init --preset gaming --dry-run`.
The wizard shows the plan and asks before saving. Review the generated
worker rules before enabling them in HTCondor. See the
[setup guide](GUIDE.md#configure-a-machine) for GPU sharing, game detection
and repeatable commands for agents.

## Install only what you need

For two worktrees on one machine, preview the local profile first.

```sh
python3 setup.py doctor
python3 setup.py install --profile local --dry-run
```

To install, repeat the last command without `--dry-run`. Paste the
printed PATH line into your terminal, then follow the
[project guide](GUIDE.md). Setup creates a private copy of the pinned
tools, one launcher and suggested `AGENTS.md` in `~/.local/share/agent-workflows`.
Use `--prefix PATH` for another **new** directory and repeat it on later
commands. No administrator privileges, pip packages or shell edits are
required. Your coding agent can use `agent-workflows` once it is on its PATH.

| Profile | Subcommands under `agent-workflows` | Included guidance |
| --- | --- | --- |
| [local](GUIDE.md#local) | `coordination` and `handoff` | Linked worktrees |
| [shared](GUIDE.md#shared) | Same two commands | Separate clones and an SSH tunnel |
| [distributed](GUIDE.md#distributed) | Both plus `init`, `status`, `explain` and `pool` | Resource requests, job watches and result verification |
| [gpu](GUIDE.md#gpu) | Same as distributed | VRAM budgets and inference activity |

For older kits, [migrate standalone commands](GUIDE.md#moving-from-standalone-commands).
Use `upgrade --profile NAME --dry-run`
to preview switching profiles. The shared and GPU options change the
project instructions. Service setup, credentials, hooks and live submissions
remain explicit steps. `doctor` checks for commands on PATH. It cannot
verify accounts or pool access. See [which workload takes priority](GUIDE.md#which-workload-takes-priority)
for the separate workstation and GPU settings.

## Update or remove

Open the newer extracted kit or update a clean clone with `git pull
--ff-only`. Upgrade uses the pins in that copy. Omit `--profile` to
keep your current profile, or supply it to change profiles.

```sh
python3 setup.py upgrade --dry-run
python3 setup.py upgrade
python3 setup.py uninstall --dry-run
```

Run `python3 setup.py uninstall` to remove the managed files. Setup
refuses to replace unrelated directories and stops if installed files
changed. Keep custom instructions, credentials and results outside the
installation. Manually configured services and project files remain yours.

## Development

`python3 -B -m unittest discover -s tests` checks the setup logic.
`python3 -B bundle.py dist` builds the offline kit with both verified
upstream archives and a checksum file. The project uses the
[MIT licence](LICENSE). Each upstream archive retains its own licence.
