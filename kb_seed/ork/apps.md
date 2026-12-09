# Apps and services (appctl)

<!-- if !apps -->
> **Not available on this installation:** it has no systemd (for example a container), so
> `appctl` cannot install apps nor scheduled jobs. What follows describes installations made with
> `install.sh`.

<!-- endif -->
Anything that must stay up is a systemd unit made by `appctl` (never `nohup`, `&` or a tmux
window: they die at the first reboot and the user gets a 502).

    python3 {ork_home}/appctl.py install NAME --project SLUG --port N --exec "CMD"
        [--keys K1,K2] [--memory 600M] [--desc TEXT] [--url URL] [--log REL]
        [--workdir REL] [--env K=V ...] [--no-start]
    python3 {ork_home}/appctl.py list | status NAME | logs NAME | restart NAME | stop NAME | uninstall NAME

- The unit has `Restart=always`, a `MemoryMax` limit, logs in `<project>/logs/<name>.log`, and
  receives the `--keys` straight from the vault (only entries assigned to the project; no
  plain-text secrets in the unit).
- Ports above 19000, bound to `127.0.0.1` only. Public routing (nginx, TLS) is global
  configuration: only with the user.
- Apps appear in Ork → Settings → Services (`{ork_url}/#/settings/services`) with their state,
  memory, port, public URL and logs.
- Run heavy commands (ffmpeg, scraping, models) with `timeout`, never with infinite loops; check
  for orphan processes afterwards (`pgrep -af ffmpeg`).
