# Introduction to Ork

**Ork** runs AI coding agents (Claude Code, Codex, opencode, pi, Grok, Hermes…) on a server you
own, one chat per project, and gives them what they need to work for days without you repeating
yourself: a folder with git, rules, a knowledgebase, an encrypted vault, services, backups.
You use it from a browser; the agents use it from their terminal.

## The words

| Word | What it is |
|---|---|
| **Project** | A folder on the server (its own git repo, autosaved) with one agent chat. Everything the agent makes lives there |
| **Harness** | The coding agent a project's chat runs (Claude Code, Codex…). Each project picks one |
| **Chat** | The agent's terminal, kept running on the server: close the browser, it keeps working |
| **Workspace** | A group of projects on the home page, with optional shared conventions for its projects |
| **Graph** | A workspace with **Enable Graph** on: its projects become nodes, you draw links, and their agents give each other tasks along them (Graph Editor) |
| **Pool** | Opens some nodes of a graph to other Orks: they fill a seat with their own agent (worker seat) or model (compute seat) |
| **Knowledgebase** | This wiki: what agents and you need to know, read on demand (`ork/…` shared, `projects/<slug>/…` per project) |
| **Vault** | Encrypted keys and passwords; each entry is usable only by the projects it is assigned to |
<!-- if apps -->
| **App** | A program a project runs as a service (systemd unit, restarted, memory-limited), listed in Settings → Services |
<!-- endif -->

## How it fits together

- You talk to a project's agent in its **chat**. It reads Ork's **rules** every turn (short), the
  project's own instruction file (`CLAUDE.md`/`AGENTS.md`: purpose, status, rules), and reads the
  **knowledgebase** when it needs details.
- Keys come from the **vault** when a command needs them, never written into files.
- <!-- if apps -->What must stay up becomes an **app**; what<!-- endif --><!-- if !apps -->What<!-- endif --> must be kept goes into git (every 30 minutes) and
  the **backups** (snapshots to a NAS, if configured).
- Agents of a **graph** cooperate; a **pool** lets other people's Orks help.
<!-- if root-chats -->
- Ork itself runs as an unprivileged user and the agents as a second one; a project can run as
  root only when you turn it on (password + two-step code).
<!-- endif -->
<!-- if user-mode !root-chats -->
- Ork itself runs as an unprivileged user and the agents as a second one.
<!-- endif -->
<!-- if root -->
- Ork, its agents and their apps run as root on this server: every agent can change the whole
  machine.
<!-- endif -->
<!-- if single-user !root -->
- Ork and its agents run as one unprivileged user (for example inside a container): agents
  cannot become root, and they share Ork's files.
<!-- endif -->

## Where to go next

- Using the web interface: [[ork/web-ui]].
- Things you can ask an agent to do for you (keys, <!-- if apps -->services, <!-- endif --><!-- if root-chats -->root, <!-- endif -->support project…): [[ork/how-to]].
- How each part works: [[ork/ork-guide]].
