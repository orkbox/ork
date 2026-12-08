<div align="center">

<img src="assets/logo.svg" width="96" height="96" alt="Ork logo">

# Ork

### The harness for your harnesses.

**Any harness. Any model. Anywhere. Any time. Any combination.**

[![CI](https://github.com/orkbox/ork/actions/workflows/ci.yml/badge.svg)](https://github.com/orkbox/ork/actions/workflows/ci.yml)
[![License: AGPL v3](https://img.shields.io/badge/license-AGPL--3.0-blue.svg)](LICENSE)

<a href="https://video.orkbox.com/"><img src="assets/welcome-preview.webp" width="720" alt="Ork: one control room for all your AI coding agents (watch the video)"></a>

[Watch the video](https://video.orkbox.com/) · [orkbox.com](https://orkbox.com/about/) · [ork-cli](https://github.com/orkbox/ork-cli)

</div>

---

A harness like Claude Code, Codex or opencode is a great agent. It is also **one vendor's agent,
on one machine, talking to the models that vendor chose, in a session that lives in one
terminal.** Every harness keeps its own memory, its own config, its own instruction files, its
own idea of where your keys go.

Ork does not try to be a better agent. **It is the layer above the agents.** It makes the three
choices that every harness bundles together (*which agent, which model, which machine*)
independent of each other, and it keeps your workspace the same whichever way you set them:
your files, git history, rules, knowledge, keys and running apps.

```
        pick any            pick any                 pick any
   ┌──────────────┐    ┌──────────────────┐    ┌───────────────────┐
   │ Claude Code  │    │ your subscription│    │ the Ork server    │
   │ Codex CLI    │    │ vendor API key   │    │ home server / NAS │
   │ pi           │ ×  │ OpenRouter       │ ×  │ gaming PC         │
   │ opencode     │    │ llama.cpp        │    │ laptop            │
   │ Grok Build   │    │ Ollama · vLLM    │    │ any VPS           │
   │ Hermes Agent │    │ your own GPU     │    │                   │
   └──────────────┘    └──────────────────┘    └───────────────────┘
                              │
             ┌────────────────┴─────────────────┐
             │       the same workspace          │
             │ files · git · rules · knowledge   │
             │ vault · services · backups · chat │
             └───────────────────────────────────┘
```

---

## What a harness gives you, and what Ork adds

| | A harness on its own | With Ork |
|---|---|---|
| **Agent** | one, from one vendor | six, side by side, a different one per project |
| **Model** | the ones that harness supports | any of them, including models on your own hardware, chosen per project |
| **Machine** | the one you started it on | any machine you can SSH into, chosen per project |
| **Session** | lives in one terminal | always on, on a server, open from any browser, phone included |
| **Rules** | one instruction file per harness, each with its own format | one shared context, written once, delivered to every harness in the format it reads |
| **Knowledge** | the harness's private memory | one knowledgebase that every agent reads and writes, and that you edit too |
| **Keys** | in each harness's config, or your shell | one encrypted vault, loaded only when needed |
| **What the agent builds** | runs until you close the terminal | managed services with restarts, logs and memory limits |
| **Safety net** | whatever you set up | every project in git with autosave, scheduled backups |
| **Overview** | one terminal per agent | one dashboard for every project, agent, model and machine |

**What a harness knows stays in that harness. What Ork knows belongs to you and works with all of them.**

---

## 🕐 Any time

Harnesses run where you start them, so a sleeping laptop stops the agent. In Ork every chat runs
on a server that stays on. Start a task on your phone at the station, check it at lunch, review
the commit from the couch. Close the tab: the agent carries on, and the session is still there
when you come back from any device.

## 🧩 Any harness

Six agents installed with one click, and **you can run them side by side**. Claude Code on the
product, Codex on the backend, pi on the experiments, Hermes for the one task it does best. They
all get the same rules, the same knowledgebase and the same vault, because Ork writes the shared
context into whatever file each harness reads (`CLAUDE.md`, `AGENTS.md`, …). Something Claude
recorded on Monday is there for Codex on Tuesday. A new harness comes out? It joins the same
workspace, and you don't migrate anything.

## 🧠 Any model

A harness ties you to the models it supports. Ork decouples the model from the agent and the
machine: your Claude subscription in one project, OpenRouter in another, **a free model on the
gaming PC under your desk** in a third, all at the same time. Use frontier models where quality
matters and your own GPU where privacy or cost matters. Keys live in one vault and never end up
in code or config files.

## 🌍 Anywhere

A harness runs on the machine you're sitting at. In Ork, **where the agent runs is a setting.**
Put it on the Ork server, your home server with the big disk, the NAS next to your photos, your
laptop with your toolchain, or a throwaway VPS for risky experiments. Ork syncs the files, keeps
git and backups, and shows the chat as if it ran locally. The control plane stays small and
always on; the heavy work goes to wherever the data and the hardware are.

## 🔀 Any combination

This is the point. **Every project is its own combination, and they all run together.**

### One Ork, one Tuesday

| Project | Agent | Model | Runs on | Why |
|---|---|---|---|---|
| `shop` | Claude Code | Claude subscription | the Ork VPS | the live product: best agent, best model, deployed as a service |
| `api` | Codex CLI | ChatGPT login | the Ork VPS | a second vendor's view on the backend |
| `photo-index` | Claude Code | Claude subscription | your NAS | 400 GB of photos stay where they are |
| `side-quest` | pi | llama.cpp on your gaming PC | the Ork VPS | free tokens for a hobby project |
| `research` | Hermes Agent | OpenRouter | the Ork VPS | an open model picked for the job |
| `scratch` | Claude Code | Claude subscription | a throwaway VPS | trying a dodgy repo away from production |

Six projects, four agents, four model sources, three machines, **one dashboard, one vault, one
knowledgebase, one set of rules.** Tomorrow add a seventh on a GPU box or a new harness: it starts
with the same rules and everything the other agents have already written down.

*Swap the agent, the model or the machine. The workspace stays.*

---

## Why Ork

- **The layer above the agents**, not another agent: it makes harnesses, models and machines interchangeable.
- **Combinations, not a stack**: agent × model × machine, chosen per project, all running at once.
- **One workspace for every agent**: shared rules, a shared knowledgebase, one vault, git for everything.
- **Self-hosted**: your code, your keys, your machines.
- **Always on**: sessions survive closed laptops and device changes.
- **Light**: a Python server, tmux and SQLite. No Kubernetes, no cloud account.
- **Open source**: AGPL-3.0, with a commercial license available.

> **Experimental:** the **Graph Editor** (a workspace's projects as a graph of agents that give
> each other tasks) and **Pools** (seats of that graph filled by other people's Orks) work and
> ship enabled, but their behaviour and APIs may still change. See
> [Graph Editor](docs/graph-editor.md) and [Pools](docs/pools.md).
>
> **Today:** every harness can run on a remote machine (Ork installs it there over SSH);
> self-hosted models work with the harnesses that accept custom endpoints (all of them except
> Claude Code), on the Ork server or on a machine it can reach. See
> [Remote hosts](docs/remote-hosts.md) and [Harnesses](docs/harnesses.md).

---

## Quick start

```sh
sudo git clone https://github.com/orkbox/ork.git /opt/ork
cd /opt/ork
sudo ./install.sh --domain ork.example.com --email you@example.com
```

The script installs what Ork needs, creates the systemd services, creates the `admin` user and
prints its password, sets up nginx with a Let's Encrypt certificate (when the DNS already points
to the server) and starts Ork. Without `--domain`, Ork listens on `127.0.0.1:8888` only: put your
own reverse proxy in front. See [docs/installation.md](docs/installation.md).

**Requirements:** Debian or Ubuntu with systemd and root access, Python 3.10+. Ork itself runs as
an unprivileged user and its agents as a second one (see [SECURITY.md](SECURITY.md)). Optional: a
domain for HTTPS, [Tailscale](https://tailscale.com) to reach machines at home.

### First five minutes

1. Open `https://ork.example.com` and log in as `admin`. The welcome card links to the guides.
2. **Settings → Security**: turn on two-factor authentication.
3. **Settings → Services → Harnesses**: install a harness, for example Claude Code, and log it in.
4. Create a project (the **+** in *Main Workspace*) and open its chat.
5. Create a second project with a **different harness, model or machine**, and see that both
   share the same rules and knowledgebase.

### From the terminal: ork-cli (coming soon)

[ork-cli](https://github.com/orkbox/ork-cli) is the command-line and terminal client for Ork:
projects, chats, files, vault and services from your own machine. It is released separately,
shortly after Ork 0.1.0.

---

## Documentation

[Installation](docs/installation.md) ·
[Configuration](docs/configuration.md) ·
[Architecture](docs/architecture.md) ·
[Harnesses](docs/harnesses.md) ·
[Knowledgebase](docs/knowledgebase.md) ·
[Remote hosts](docs/remote-hosts.md) ·
[Graph Editor](docs/graph-editor.md) ·
[Pools](docs/pools.md) ·
[Backups](docs/backups.md) ·
[Security](SECURITY.md) ·
[Contributing](CONTRIBUTING.md) ·
[Changelog](CHANGELOG.md) ·
[Licensing](LICENSING.md)

Inside Ork, the knowledgebase starts with an introduction, a guide to the web interface and a
page of things the agents can do for you.

## Support

Questions and bugs: [GitHub issues](https://github.com/orkbox/ork/issues) or
[support@orkbox.com](mailto:support@orkbox.com). Security problems: see [SECURITY.md](SECURITY.md).

## License

Ork is free software under the [GNU Affero General Public License v3.0](LICENSE). If you can't
meet the AGPL's terms (for example, to offer a modified Ork as a hosted service without
publishing your changes), a commercial license is available: see [LICENSING.md](LICENSING.md).

Copyright © 2026 Orkbox (orkbox.com). "Ork", "Orkbox" and the Ork logo are trademarks of their owner. The license covers the code, not
the names and logo: a modified version distributed to others must not present itself as Ork or
use the logo in a way that suggests it is the official project.
