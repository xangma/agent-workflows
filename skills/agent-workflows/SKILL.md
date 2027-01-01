---
name: agent-workflows
description: Set up or demonstrate xangma's Agent Workflows toolkit for Git worktrees, shared agent check-ins, tested handoffs and optional HTCondor execution. Use when someone wants to adopt, diagnose, upgrade or remove this toolkit.
---

# Agent Workflows

Use the [public project](https://github.com/xangma/agent-workflows) or its
extracted release. Work from the folder containing `setup.py` and
`manifest.json`. The installer is a Python script. It needs no pip packages.

1. Run `python3 setup.py doctor`. Read `GUIDE.md` for the requested mode.
   A command on PATH only shows availability. Recommend `local` for
   linked worktrees, `shared` for separate clones, `distributed` for a
   pool or `gpu` for inference sharing. Keep optional services opt-in.
2. Run `python3 setup.py demo` for a disposable example. Use `demo shared`
   for the temporary loopback board. Use `demo status --json` to
   verify two jobs sharing a single CPU or `demo pipeline` to test Git trees.
   Both require a Docker build and a disposable scheduler. A clone fetches pinned
   packages. The offline ZIP includes them. Report the final checks.
3. Preview with `python3 setup.py install --profile local --dry-run`,
   substituting the chosen profile. For an existing install use `upgrade`.
   Apply the requested change without `--dry-run`. Use the same
   `--prefix` on later operations. Use `upgrade --cli-only` to preserve
   pinned components when needed. Run `agent-workflows doctor` after setup.
4. Show the session PATH command and generated `AGENTS.md`. Incorporate
   the relevant lines into existing project guidance only if requested.
   Preserve other instructions. Keep credentials out of projects.
5. For a worker or client with the pool tools installed, preview with
   `agent-workflows init --preset ROLE --json`. Choose `gaming` for a
   desktop, `inference` for a model server, `batch` for a dedicated worker
   or `client` for a trusted MCP launcher. Review settings and conflicts
   before adding `--yes` to save. Keep activation separate. Shared GPU
   mode needs a fresh desktop monitor, gateway and real scheduler ledger.
6. Use `agent-workflows coordination`, `handoff` or `pool` for the
   component commands. On a configured pool use `agent-workflows status
   --json` and `agent-workflows explain CLUSTER.PROC --json` for read-only
   checks. Separate scheduler evidence from current capacity observations.

An installation does not authorise a real submission, model call, client
hook, merge, push, system service or public endpoint. For removal preview
`python3 setup.py uninstall --dry-run`. Preserve any reported local edits.
