# Instructions for any agent working on this repo

The rules are in CLAUDE.md and apply to every agent (Claude, Nordlys, Qwen, Codex, humans).

Minimum loop:

```bash
cat STATE.md                       # where we are
pip install -e ".[all]"
pytest -q && NBD_OFFLINE=1 nbd demo all
nbd pull-data                      # live data cache from the fetch-data release (if it exists)
# ... work on a branch, open a PR, CI must pass ...
# update STATE.md before you stop
```

Coordination: GitHub issues are the task queue (template "Task"). Claim an issue by assigning or
commenting before you start; link the PR to it. One branch per issue.
