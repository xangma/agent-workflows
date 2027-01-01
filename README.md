# Agent Workflows

Two coding agents edit the same file. Can their changes merge, and do
the passing tests still cover the commits about to land?

[Watch the interactive replay](https://xangma.github.io/agent-workflows/) ·
[Download the offline kit](https://github.com/xangma/agent-workflows/releases/download/v0.1.0rc1/agent-workflows-0.1.0rc1.zip) ·
[Set up your project](GUIDE.md)

| When you want to | Use |
| --- | --- |
| See overlapping edits before a commit, locally or across machines | [Agent Coordination](https://github.com/xangma/agent-coordination) |
| Preview a merge and catch stale test results | [Agent Handoff](https://github.com/xangma/agent-handoff) |
| Run jobs on spare workstations, track completion and share GPUs | [HTCondor Agent](https://github.com/xangma/htcondor-agent) |

Each tool works independently. Start on one machine with Git and Python.
You can try the examples without a model, API key or coding agent account.

## Quick start

Use Python 3.9+ with SQLite and Git supporting `git merge-tree --write-tree
--name-only -z`. Python 3.11+ covers all profiles. On Windows use `py -3`.

```sh
git clone https://github.com/xangma/agent-workflows.git
cd agent-workflows
python3 setup.py
```

Press Enter to run the first demo. For a direct start, use
`python3 setup.py demo`. The two scripted agents work in a disposable Git
project. Look for the intentional conflict, the rejected stale result
and a final `PASS`. Your working tree and agent settings stay untouched.

A clone downloads the selected public packages on demand and checks
their SHA-256 hashes against [manifest.json](manifest.json). For offline
use, extract the kit above and run the same Python command inside it.
The Docker examples need Docker Compose and network access for the initial
image build. The plain Python examples work offline from the kit.

## Ask your coding agent

Paste this into a coding agent with terminal access.

> Help me set up https://github.com/xangma/agent-workflows. Read the
> setup skill in skills/agent-workflows/SKILL.md. Run doctor and the
> disposable local demo. Recommend a profile for my environment, show me
> the dry run, then install the local tools for my user. Show me how to
> use them in a project. Leave my existing settings and services alone.

## Try the whole workflow

With Python 3.11+, Git and Docker Compose for Linux containers, run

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

## Install only what you need

```sh
python3 setup.py doctor
python3 setup.py install --profile local --dry-run
python3 setup.py install --profile local
```

Paste the printed PATH line into your terminal, then follow the
[project guide](GUIDE.md). Setup creates a private copy of the pinned
tools, launchers and suggested `AGENTS.md` in `~/.local/share/agent-workflows`.
Use `--prefix PATH` for another **new** directory and repeat it on later
commands. No administrator privileges, pip packages or shell edits are
required. Your coding agent can use the commands once they are on its PATH.

| Profile | Commands | Included guidance |
| --- | --- | --- |
| [local](GUIDE.md#local) | `agent-coordination` and `agent-handoff` | Linked worktrees |
| [shared](GUIDE.md#shared) | Same two commands | Separate clones and an SSH tunnel |
| [distributed](GUIDE.md#distributed) | Both plus `htcondor-agent` | Resource requests, job watches and result verification |
| [gpu](GUIDE.md#gpu) | All three | VRAM budgets and inference activity |

The shared and GPU options change the project instructions. Service setup,
credentials, hooks and live submissions remain explicit steps. Discovery
checks for commands on PATH. It cannot verify accounts or pool access.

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
