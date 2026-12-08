# Harnesses

A *harness* is the coding agent that runs a project's chat: it wraps a model in a loop with
tools, a terminal and the project's files. Ork installs, launches and resumes harnesses; it does
not run the agent loop itself.

## Supported harnesses

| Harness | Instruction file in the project | Installed as | Custom endpoint |
|---|---|---|---|
| Claude Code | `CLAUDE.md` | Anthropic's native installer | no (Anthropic API only) |
| Codex CLI | `AGENTS.md` | npm package, on Ork's Node.js runtime | yes (Responses API, keyless) |
| opencode | `AGENTS.md` | npm package, on Ork's Node.js runtime | yes (keyless) |
| pi | `AGENTS.md` | npm package, on Ork's Node.js runtime | yes (keyless, or key from the vault) |
| Grok Build | `AGENTS.md` | npm package, on Ork's Node.js runtime | yes (keyless) |
| Hermes Agent | `AGENTS.md` | PyPI package in its own virtualenv | yes (keyless, ≥ 64k context) |

The project's harness is chosen when the project is created (new-project wizard).

## Installing, updating, removing

**Settings → Services → Harnesses** lists every harness with its state and version, and offers
Install, Update and Uninstall (uninstall only when no project uses it). The new-project wizard
also offers "Install…" on a harness that is not installed yet. Each job runs in its own systemd
scope with a time and memory limit; its log is in `<data folder>/logs/harness-<id>.log`.

Installations go into the home folder of Ork's user (`$HOME`): no system packages are added.
The npm-based harnesses share one Node.js runtime that Ork downloads to
`$HOME/.local/share/ork-runtimes/`.

## Logins

Ork never handles harness credentials and never passes API keys to a chat. Each harness keeps
its own login: the first time, sign in **inside the chat** with the harness's own command or
screen (for example the sign-in screen Claude Code shows at first start, `/login` in pi,
`opencode auth login`, or the device-code sign-in of Codex and Grok). Keys you keep in the vault
can be copied from **Vault** at that moment.

pi can store a *reference* instead of a key: log in with
`!python3 <ork folder>/vault.py get NAME`, and pi runs that command at each start, so the key
stays in the vault. The entry must be assigned to the project (Ork → Vault); the one picked
in the project wizard is assigned automatically.

Harnesses are installed into the harness user's HOME (`/var/lib/<instance>-harness` by default),
so their logins and settings belong to that user, not to Ork's.

## Models through an OpenAI-compatible endpoint

The "Remote model" option of the new-project wizard runs a harness against any
OpenAI-compatible API: a llama.cpp, Ollama, LM Studio or vLLM server on your network, or a
provider such as OpenRouter. You give the base URL (e.g. `http://100.64.0.10:8080/v1`), Ork
reads the model list and the context window when the server reports it, you pick the model and
the harness. Ork writes only the URL and the model into the harness's own configuration, never a
key: endpoints that need a key work with pi (vault reference), the others need a keyless
endpoint (for example one reachable only on your private network).

Before such a chat starts, Ork checks that the endpoint answers and retries for about 30
seconds, so a machine that is waking up does not break the chat.

## What Ork gives each harness

- The shared context, in the harness's global instruction file (or in a block at the top of the
  project file when the harness has none).
- The project rules (vault entries the project may use, its knowledgebase pages), in a per-project
  file when the adapter sets `project_rules_rel`, otherwise in the same block.
- The workspace context, where the harness supports it.
- `/wrap`, as a custom command when the harness supports them, otherwise as instructions.
- Its data folders in the backups (logins excluded).

## Adding a harness

Create a module in `harnesses/` based on `harnesses/base.py` and register it in
`harnesses/__init__.py`. Check the harness's current documentation for: the launch and resume
flags, where it stores conversations, which instruction files it reads and from which folders,
and whether it supports custom commands and custom endpoints. Add its notes as
`prompts/harness_<id>.md`.
