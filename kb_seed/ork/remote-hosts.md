# Remote hosts

A project's chat can run on another machine (workstation, GPU server, second VPS) while the user
keeps working from Ork. Ork starts the harness there over SSH and keeps the project folder in
two-way sync (Mutagen).

- The remote chat reads its own rules (Ork's block at the top of its project file): the vault,
  `appctl.py` and `team.py` are not on that machine; keys are asked from the user.
- Git is managed by Ork on its copy (autosave); `.git` is not synced.
- Not synced: `node_modules/`, `.venv/`, `venv/`, `__pycache__/`, `.cache/`.
- The knowledgebase is reachable from the remote machine only if it can reach Ork's address
  (e.g. the same tailnet).
- Services started there are that machine's business: ask the user before leaving anything
  running.
