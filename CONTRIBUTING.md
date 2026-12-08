# Contributing

Thanks for helping improve Ork. Bug reports, fixes, documentation and new harness adapters
are welcome.

## License of contributions

Ork is dual-licensed (AGPL v3.0 and commercial, see [LICENSING.md](LICENSING.md)). Every
contribution is made under the [Contributor License Agreement](CLA.md): you keep your copyright
and grant the maintainer the right to distribute your contribution under both licenses. Tick the
box in the pull request template to agree. Be kind: see the [code of conduct](CODE_OF_CONDUCT.md).

## Reporting issues

Open an issue with: what you did, what you expected, what happened, the Ork version (git
commit), the OS, and the relevant logs (`journalctl -u <instance>` and
`journalctl -u <instance>-kb`). Remove keys, passwords, domains and IP addresses first.
Security problems: see [SECURITY.md](SECURITY.md), do not open a public issue.

## Development setup

Ork needs only Python 3 (standard library, plus `cryptography` for the vault) and the system
tools listed in [docs/installation.md](docs/installation.md). To run a throw-away instance next
to a real one:

```sh
export ORK_INSTANCE=orkdev ORK_HOME=/tmp/orkdev ORK_PORT=19888 ORK_KB_PORT=19788 \
       ORK_VAULT_KEY=/tmp/orkdev/vault.key ORK_NO_SCHEDULER=1
mkdir -p "$ORK_HOME"
python3 server.py adduser dev
python3 server.py
```

`ORK_NO_SCHEDULER=1` keeps the instance passive: no autosave, no backups, no service
installation.

## Tests

    pip install -r requirements-dev.txt
    tools/test.sh            # lint + unit tests: what CI runs on every push and pull request

- `tests/unit/`: fast pytest tests (no network, no root, a throwaway `ORK_HOME`). Add one with every fix.
- `tools/test.sh e2e DIR`: end-to-end tests with two Ork instances on loopback (needs tmux and git,
  ports 19840–19870). CI runs them on demand (Actions → CI → Run workflow → e2e).
- Never commit notes or memory files of coding agents (`CLAUDE.md`, `AGENTS.md`, `.claude/`…): they are
  ignored, and lint fails if one is tracked.

## Code style

- Python standard library first; a new dependency needs a strong reason.
- Plain English everywhere: code, comments, messages, UI.
- Comments are short and functional: say what a piece of code does and why, not its history.
- No host-specific values in code or prompts (domains, paths outside Ork, IP addresses, names):
  use `config.py` (settings, constants, placeholders such as `{ork_url}`).
- Keep the UI dependency-free (`index.html`, `kb.html`).
- A new harness is a module in `harnesses/` based on `harnesses/base.py`; check its flags,
  history location and instruction files against its current documentation.

## Pull requests

- One topic per pull request, with a clear description and how you tested it.
- Keep changes focused; avoid unrelated reformatting.
- Update the documentation in `docs/` when behaviour changes.

## Contributor agreement

Ork is offered under the GNU AGPL v3.0 and under a commercial license (see
[LICENSING.md](LICENSING.md)). By submitting a contribution you agree that:

1. you have the right to submit it (it is your own work, or you are allowed to contribute it);
2. it is licensed to the project under the GNU AGPL v3.0; and
3. you grant the project maintainer a perpetual, worldwide, non-exclusive, royalty-free right to
   use, modify, sublicense and relicense your contribution, including under commercial terms.

You keep the copyright of your contribution.

### Sign-off (DCO)

Sign every commit to certify the [Developer Certificate of Origin](https://developercertificate.org):

```sh
git commit -s -m "Describe the change"
```

This adds a `Signed-off-by: Your Name <you@example.com>` line, which also records your
acceptance of the agreement above.
