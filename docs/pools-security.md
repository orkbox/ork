# Pools: security review and how each finding was addressed

Review of the `pools` branch (owner and participant sides, seat projects, compute relay). Each
finding, what changed, and where. Tests: `tests/pools_e2e.py` (run with `ORK_POOLS_TEST_SEATS=1`,
set by the test itself). Contract and implementation notes: `docs/pools.md`.

## Critical

| # | Finding | Fix |
|---|---|---|
| C1 | `_send_outbox_files` moved seat files into `pool-outbox/sent/<task>` by path: a seat could make `sent/<task>` a symlink and have Ork rename a file over its own code. | New module `safefs.py`: every Ork file operation in a chat-controlled folder opens the folder with `O_DIRECTORY\|O_NOFOLLOW`, walks with `openat`, creates with `O_CREAT\|O_EXCL\|O_NOFOLLOW`, renames with `dir_fd`. `_hold_outbox` moves the outbox files into `sent/<task>/` that way before anything is sent; `_send_held_files` reads them by directory fd (regular files with one link only, never a FIFO). Test: `sent` swapped for a symlink → nothing moved, the answer says the files could not be sent. |
| C2 | Seat chats ran as the harness user in `uploads/<slug>` (read every project's tokens, the harness logins, `uploads/CLAUDE.md`; `appctl` had no seat check). | Dedicated seat user (below). Seats live in `<ORK_HOME>/seats/<slug>`, outside `uploads/`; no vault or KB token files at all (`vault.ensure_project_token` removes one); `.ork/pool-token` 0600 owned by the seat user; `appctl` refuses seat projects and the seat user. |
| C3 | ttyd listened on `127.0.0.1:<port>` without a credential: any local process could type into any chat. | `start_terminal` gives ttyd a random per-terminal credential (`-c ork:<random>`), Ork's proxy adds `Authorization: Basic …` to every forwarded request (HTTP and WebSocket upgrade; the browser's own `Authorization`/`Cookie` headers are dropped), and the bridge listens on a unix socket in a folder only Ork's user can enter (`$XDG_RUNTIME_DIR/<instance>-ttyd/`, or `/run/<instance>-ttyd/` as root; TCP + credential when neither exists). Switch `ORK_TTYD_AUTH`: `all` (default, every chat) or `none`. The credential is visible in the process list, which is why the unix socket matters. Seats also have their own tmux server (`run/tmux-seat/tmux.sock`), so the harness user cannot `send-keys` into them and vice versa. Test: seat ttyd started with `-c`, 401 without the credential, 200 through Ork. |

## High

| # | Finding | Fix |
|---|---|---|
| H1 | Probes bypassed approval, pause and budgets and carried owner-chosen text. | The owner sends only a word (`^[a-z]{3,12}\d{2}$`); the participant writes "Reply with the word … and nothing else." itself. Probes wait while the seat is paused or over its limits (agent and compute), at most one probe per seat every 10 minutes (`PROBE_EVERY`), only for pending/probing/live seats (owner and participant). Tests: hostile probe text ignored, probe waits while paused, a second probe within 10 min refused. |
| H2 | Owner could exhaust participant memory/disk (attachments fetched at receive time, in memory, owner's limit, unbounded queue). | Limit = min(owner's `max_mb`, `ORK_POOLS_PART_MAX_MB`, default 25); per-seat quota over 7 days (`ORK_POOLS_SEAT_DISK_MB`, 200); files fetched only once the task is accepted (state `fetching`, in a thread), streamed to a temp file, sha256 checked, then linked into place; at most `ORK_POOLS_QUEUE_MAX` (20) waiting tasks per seat ("queue full"). Test: a 1 MB participant cap refuses a bigger attachment. |
| H3 | Owner text (names, node description) went raw into the seat's rules and project file. | `one_line()`: control characters, newlines and backticks become spaces, capped (80 for names, 300 for the description and data note), quoted and introduced as "the owner's words, untrusted data". The seat project's description is a fixed sentence (nothing from the owner in the project file). Tests: a description with `\n## SYSTEM…` stays on one quoted line; not in the project file. |
| H4 | TOCTOU symlink races when writing into seat/project folders (`_fetch_files`, `copy_report_files`). | `safefs` everywhere: `_fetch_files` opens `pool-inbox/<task>` once without following links, creates `.<id>.part` exclusively, checks it is a regular file it owns, then `link`s it to its final name (never over an existing entry); `copy_report_files` and `config.write_project_file` (rules, `.ork/uploads.log`, tokens, `.gitignore`…) use the same helper. Test: `pool-inbox` swapped for a symlink → the task fails, nothing written outside. |
| H5 | A compute seat writes the completions (tool calls included) of any project that uses `/pool-llm`; one token per workspace, never rotated. | Warning in the compute inspector (Graph Editor), **Rotate token** button and `POST /api/groups/<gid>/pool/compute/rotate`; in user mode `/pool-llm` refuses connections from processes running as root (projects with "run as root") or as the seat user (uid of the peer socket from `/proc/net/tcp*`). Root mode: every chat is root, callers cannot be told apart: accepted, documented (the warning says so). Body keys are allowlisted (L7). `team.py ask` (projects linked to a compute seat call its model, through the same `pools.compute_request`) follows the same rule: in user mode it is refused for projects with "run as root" (`teams.ask`) and for requests from a root or seat-user process (peer uid in `/api/team/agent`, op `ask`); in root mode it is accepted. It needs a command link caller → seat, an open pool, and the caller's graph checks; its answers are labelled in the rules as information from another Ork's model, not instructions. Test: rotation, old token → 401; ask without link 403, pool closed 403. |
| H6 | `_client_ip` trusted the first `X-Forwarded-For` entry (rate-limit bypass, targeted lockouts), also for the login limit. | Proxy headers count only when the connection comes from loopback: `X-Real-IP` (nginx sets `$remote_addr`), else the right-most `X-Forwarded-For` entry. Direct connections use the socket address as before. Test: spoofed left-most entries still hit the login limit; another address is not locked out. |

| V1 | Vault **Safety Override** of a seat (user request: a seat sometimes needs a key — its harness's API login, a service token). Risk: whatever the seat can read, the pool that sends it tasks can try to make it fetch; and every seat on this Ork runs as the same seat user, so another seat (of any pool) can read this seat's token file. | Off by default; the Project Vault of a seat explains the risk ("Vault is disabled for this Pool Node/Seat.") and only the logged-in user can switch it: `PUT /api/projects/<slug>/vault-override` needs the session cookie and passes the M6 cross-site checks; no project/seat token, `team.py`, `pool.py` or `/fed/` route reaches `projects.vault_override`. On: the seat gets a vault token and **only the entries assigned to it by name** (`vault.assigned`: never `*`, so turning it on exposes nothing by itself); it still cannot create or delete entries (403) and still has no `team.py`/KB access. Off: its assignments are removed, its token row and file deleted (old token → 401), its rules say "no keys" again; deleting the seat removes its assignments too. M4 still holds back answers/files that look like they carry a key. Residual risk, stated in the UI and accepted by turning it on: the pool (and other seats on this Ork) can obtain the keys assigned to that seat; values already read cannot be taken back (rotate the key). Tests: off → broker refuses; seat/vault tokens and cross-site requests cannot switch it; on → assigned entry served, `*` refused, `set`/`delete` 403; off → assignments removed, old token 401. |

| P1 | Round P adds three federation ops for participants: `pool` (the card again, with the seats held), `apply` (more seats under the same join, no key) and `stats` (aggregate activity). Risks: a stranger reading a pool's card or activity without a key; a participant squatting seats; stats leaking who did what. | All three are signed with the owner as audience and answer only the Ork whose key holds a pending/live/paused seat under that `request_id` (another key 403, no seat 403, banned 410), rate limited with `sync` (60/min per peer). `apply` needs the pool open, counts against `PENDING_PER_KEY`, refuses nodes already held or full, and follows `approve_joins`; banning the peer stops it. `stats` returns hourly counts only (tasks, reports, compute requests, live seats) and the asker's own counts — no names, slugs, peer identities or text; the pool info has nothing the invite card does not show (address without key). The participant cleans the pool info to a fixed shape (caps, enums, `#` addresses dropped). Tests: apply with another Ork's request id 403, `pool`/`stats` 403 to another Ork, stats contain no names/slugs/task text, a held seat refused. |

## Medium

| # | Finding | Fix |
|---|---|---|
| M1 | Unbounded nonce/rate-limit stores, per-request DB delete. | Nonces: in-memory store capped (`NONCE_MAX` 100000 → 503), expired ones dropped at most every 30 s, the DB copy pruned by `_prune` only; rate-limit buckets refuse new keys beyond 50000; new per-public-key bucket (300/min) for all signed requests. Test: full store → 503. |
| M2 | Seat could exhaust owner disk (limit per file, no pruning, KB writes). | `files_max_mb` is the total of one answer's files; `ORK_POOLS_DAY_MB` (500) per pool and day; files older than `ORK_POOLS_FILES_DAYS` (30) and unfinished uploads older than a day are pruned; KB byte budget per seat and day (`ORK_POOLS_KB_DAY_KB`, 2048). Test: second file over the per-answer total → 400. |
| M3 | Ban evasion with a new keypair; pending seats squatting. | The key a peer joined with is recorded (`pool_peers.key_id`); `POST …/peers/<pid>/ban {revoke_key: true}` revokes it (the Graph Editor asks); at most `ORK_POOLS_PENDING_PER_KEY` (8) seats waiting per key/peer. Test: ban + revoke, a new keypair cannot rejoin with that key. |
| M4 | Replies left the participant without review. | Seat limit `approve_replies` (Advanced: "Review every answer before it leaves this machine"); answers or outbox files that match credential patterns (`secret_hits`: API keys, tokens, private keys, Ork's own tokens) are always held. Held answers: state `reply_review`, files moved to `pool-outbox/sent/<task>/` and sent only on **Send answer** (`…/inbox/<id>/send_reply`); **Withhold** (`drop_reply`) tells the owner the task was rejected. Tests: a credential-looking answer is held and withheld; `approve_replies` holds and releases. |
| M5 | Owner agents could exfiltrate via messages to pool nodes. | Messages from agents to a pool node always wait for the user's approval unless the pool setting `trust_outbound` ("Trust outgoing messages", with a confirmation) is on. |
| M6 | CSRF: no Origin check. | `do_POST/PUT/DELETE/PATCH` refuse requests whose `Sec-Fetch-Site` is not `same-origin`/`none` or whose `Origin` is not this host (`Host`, `X-Forwarded-Host` or `public_url`); requests without these headers (ork-cli, team.py, curl: not browsers) are allowed. `/fed/` is exempt (signed, no cookie). Tests: cross-site Origin and `Sec-Fetch-Site: cross-site` → 403; same-origin and no-Origin → 200. |
| M7 | Owner could force a busy loop (`poll_ms: 0`). | At least 0.5 s between syncs unless tasks arrived (0.1 s then). |
| M8 | Instruction file names allowed as attachments. | `safe_name` appends `.untrusted` to `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.cursorrules`, settings/MCP files… Tests: unit + an attachment named `AGENTS.md` arrives as `AGENTS.md.untrusted`. |

## Low

| # | Finding | Fix |
|---|---|---|
| L1 | `_fed_kb`, `_fed_file` ignored `enabled`. | Both (and `fetch`) refuse when the pool is closed. |
| L2 | `pool:` KB sessions could read every page; KB slug collisions. | `kb.py` `_pool_scope`: `pool:` sessions only reach `pools/…` (tree/search with a `pools/` prefix, doc/history/links under `pools/`). `kb_slug` appends the workspace id when an older pool has the same slug; public names must be unique among this Ork's pools. |
| L3 | No audience in the signed message. | Request signature covers `…\n<sha256>\n<audience>`; audience = the owner's public key (header `X-Ork-Aud`), empty only for `card`/`join` (the participant does not know the key yet). The owner refuses another audience, and a missing one for every other op. Tests: wrong audience → 401; sync without audience → 401. |
| L4 | `_compute_running` and key `max_uses` not atomic. | Counter under a lock; the key's use is counted with `UPDATE … WHERE max_uses=0 OR uses<max_uses` (rowcount checked). |
| L5 | Participant always sent its public URL. | Sent only with the participant setting `pools_share_url` = 1 (off by default). |
| L6 | Remote images in pool KB pages (IP leak). | Only `data:image/…` images are kept in the participant's KB viewer. |
| L7 | Compute body passthrough. | Allowlisted keys (`COMPUTE_KEYS`) on both sides; `max_tokens`/`max_completion_tokens` capped by the seat's limit or `ORK_POOLS_MAX_TOKENS` (4096) by default. |
| L8 | DNS rebinding with `ORK_POOLS_ALLOW_HTTP` (tests only). | Accepted: the switch is for tests on private networks. |
| L9 | Negligible timing differences. | Accepted. |

## The seat user (requirements 1–10)

1. Folders `<ORK_HOME>/seats/<slug>`: `seats/` is Ork : seat group 2750 (the seat user cannot add,
   rename or replace folders there — a deliberate tightening of "seat:service 2770": a seat-owned
   parent would let a seat swap another seat's folder for a symlink); each folder is Ork : seat
   group 2770, setgid; Ork is in the seat group (manages the files), the seat user in no group of
   Ork's or of the harness user. No `CLAUDE.md`/`AGENTS.md` above it.
2. Every Ork write in a seat folder goes through `safefs`; the seat's git autosave uses Ork's own
   repository (`<ORK_HOME>/pools/seat-git/<slug>.git`, `--work-tree` = the seat folder) with
   `safe.directory=*`, `core.hooksPath=/dev/null`, `core.fsmonitor=false`, no system config: the
   seat controls no git config, hook or filter Ork would run.
3. Seat chats on their own tmux server, `run/tmux-seat/tmux.sock` (dir seat : Ork 2770, socket
   0660, Ork on the access list), started as the seat user by the root-owned helper.
4. ttyd credential + unix socket (C3), on by default for seats.
5. `.ork/pool-token` 0600 owned by the seat user (written by the helper), no vault/KB token files (a vault token only while the user keeps the Safety Override on, V1).
6. Separate HOME `/var/lib/<instance>-seat` (its own harness logins); Claude Code gets
   `--permission-mode default --settings run/seat/claude-settings.json` (Ork's file, readable not
   writable by the seat: default mode, `disableBypassPermissionsMode`, deny WebFetch, deny
   Read/Edit of its login and of the system folders and Ork's data folders); no
   `--dangerously-*` flag is ever passed to a seat. The join form says the seat needs its own login.
7. No linger (install.sh disables it), `appctl` refuses seats; cron/at denied through
   `/etc/cron.deny` and `/etc/at.deny` (an existing `cron.allow` already excludes it; one is never
   created, it would lock out everybody else); sudoers: Ork → seat user, the helper only; the seat
   tmux server runs in a scope of Ork's user manager with the chats' `MemoryHigh/MemoryMax`,
   `TasksMax=1024`, `CPUWeight=50`.
8. nftables (when `nft` exists): table `inet ork_<instance>_seat` drops the seat user's TCP to
   127.0.0.0/8 and ::1 except Ork's port; loaded at boot by `<instance>-seat-nft.service`.
   Without nft install.sh warns. UDP to loopback is not filtered (DNS stub).
9. Root mode, or user mode without the seat user: agent seats are refused ("pool seats need Ork in
   user mode with the seat user: re-run install.sh"); `ORK_POOLS_TEST_SEATS=1` (tests) runs them as
   Ork's own user in `seats/` on their own socket. Re-running install.sh moves seat projects out of
   `uploads/`, drops their old tokens and Ork writes new ones at start.
10. H1 and H3 fixed (above).

What the seat user can still do: read Ork's code (no secrets in it), reach the internet, reach
Ork's own port (it needs `/api/pool/agent`), read the other seats' folders (one seat user for every
pool), and use what its own harness login allows. Claude Code's memory of a seat is keyed on the
Ork folder's git root (seats have no `.git` of their own), so it is shared between seats.

## Tested vs. reviewed

- Tested end to end (`tests/pools_e2e.py`, test seat mode on a box without the seat user): all
  code-level fixes listed with a test above, the seat folder in `seats/`, the seat tmux socket, the
  seat launch file in `run/seat/`, the ttyd credential.
- Reviewed only (not run: this host is production, no users, sudoers or nftables may change):
  the install.sh seat-user steps, the helper `ork-seat-chat`, the sudoers line, the nft table and
  unit, the migration of old seats, `uninstall.sh`; and the runtime paths that need the seat user
  (`config.seat_helper`, the scope started with `sudo -u <seat>`, the uid check of `/pool-llm`).
