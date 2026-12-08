# Guide to Ork

Reference for the agents of every project, one page per topic. New to Ork: [[ork/introduction]];
the web interface: [[ork/web-ui]]; what to ask an agent: [[ork/how-to]]. The rules themselves are in the
shared context every chat receives; these pages explain how things work. Command syntax:
each tool's `help` (`kb.py help`, `vault.py --help`, `appctl.py --help`, `team.py help`).

| Page | What it covers |
|---|---|
| [[ork/projects]] | project folders, git and autosave, uploads, chats and continuity, workspaces, reports |
| [[ork/apps]] | apps and services that must stay up (`appctl`) |
| [[ork/vault]] | keys and passwords: assignment, loading, saving new secrets, resources |
| [[ork/graph]] | workspace graph (Graph Editor): roles, links, messages, `team.py` |
| [[ork/pools]] | pools: graph seats filled by other Orks, compute seats (`team.py ask`) |
| [[ork/remote-hosts]] | projects whose chat runs on another machine |
| [[ork/backups]] | network access, backups and restore |
| [[ork/resources/index]] | the vault entries and the usage notes of machines and services |
