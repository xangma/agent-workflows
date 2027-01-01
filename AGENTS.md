# Working on Agent Workflows

For setup requests use [the setup skill](skills/agent-workflows/SKILL.md)
and [GUIDE.md](GUIDE.md). Run `python3 setup.py doctor` first. Use explicit
subcommands in scripts. The bare command opens a menu only in a terminal.
The installed `AGENTS.md` contains the chosen project's everyday instructions.

## Check a change

- Run `python3 -B -m unittest discover -s tests` from this directory.
  The release integration test runs in an extracted kit containing `packages/`.
- `python3 setup.py demo` uses disposable worktrees. Check for the expected
  conflict, stale result and final `PASS`. `demo shared` uses loopback.
  A source checkout downloads the pinned packages. The kit includes them.
- Exercise install, upgrade and uninstall under the same new temporary
  `--prefix`. Keep a user's installed profile and shell settings intact.
- `setup.py` handles commands and generated project instructions.
  `bundle.py` lists the files in the offline kit. Include any new local
  README assets and check the extracted copy. Keep package pins and
  release checksums tied to the reviewed source.
- Run `python3 setup.py demo status --json` with Docker Compose to verify
  two jobs sharing one CPU. Check the waiting and running snapshots,
  verified results and container cleanup. Do not use live pool credentials.
- In the extracted kit, `AGENT_WORKFLOWS_TEST_COMPOSE=1 python3 -B -m
  unittest discover -s tests -p test_init.py` also checks generated worker
  policies against HTCondor in an isolated container. This builds the image.
- `pipeline.py` tests fixed Git inputs in Docker. Run `demo pipeline` only
  when a container build and temporary pool are in scope. Verify three jobs,
  the skipped conflict and the final ID check. A live pool or model account
  is unnecessary for these checks.
