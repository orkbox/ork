# Backups

Ork makes scheduled snapshots of its data on an NFS share (a NAS, another server). Configure it
in **Settings → Backups**.

## How it works

- At each run the share is mounted on demand (at `/mnt/<instance>-backup`), used, then unmounted.
- Every run creates a dated snapshot folder. Files unchanged since the previous snapshot are
  hard-linked to it (`rsync --link-dest`): each snapshot is a complete, browsable copy that only
  costs the space of what changed.
- Paths keep their absolute layout inside the snapshot, so a snapshot mirrors the filesystem.
- Runs start as transient systemd units, so restarting Ork does not interrupt a backup.
- Retention keeps a number of daily, weekly and monthly snapshots (default 7 / 4 / 6).

The server needs the NFS client: `sudo apt install nfs-common`.

## Settings

| Setting | Meaning |
|---|---|
| Server, export | The NFS share, e.g. `nas.example.com` and `/volume1/backups` |
| Options | NFS mount options (default `nfsvers=4.1,soft,timeo=600,retrans=3,noatime`) |
| Subfolder | Folder on the share for this server (default: the host name) |
| Schedule | Daily at a time, or every N hours (times use the `timezone` variable) |
| Retention | Number of daily, weekly and monthly snapshots to keep |
| Sources | What to include (see below) |
| Exclusions | rsync patterns to leave out |
| Extra folders | Other folders of the host to include |

"Test" mounts the share, writes and reads a test file, and unmounts. "Run now" starts a backup
at once.

## What is saved

| Source | Content |
|---|---|
| Ork | the installation folder: code, settings, prompts, knowledgebase, logs, and a consistent copy of the database |
| Projects | every project folder (one rsync per project, in parallel) |
| Vault key | `/etc/<instance>/` |
| Claude Code | chats, memory and settings in `$HOME/.claude` (login token excluded) |
| Other harnesses | the data folders of the installed harnesses (logins excluded) |
| System | `/etc/systemd/system`, `/etc/nginx`, `/etc/fstab`, `/etc/sysctl.d` |

Virtual environments, `node_modules` and caches are always skipped: keep `requirements.txt` /
`package.json` up to date so they can be rebuilt.

Keep the vault key and the database in separate places when you copy snapshots elsewhere: the
key alone or the database alone reveals no secret, together they do.

## Without root

Ork cannot mount a share by itself when it runs without root (the default). After setting the
share in Settings → Backups, run once, as root:

```sh
sudo /opt/ork/install.sh --backup-mount
```

It writes the share into `/etc/fstab` as a `noauto,user` line for `/mnt/<instance>-backup` (with
the options from Settings), so Ork's user can mount exactly that share and nothing else. Run it
again after changing the server, the export or the options: until then Settings → Backups says
what is missing. `uninstall.sh` removes the line.

- **The NAS must let Ork's user in.** Snapshots are written as Ork's user (`id -u <instance>`), not
  as root. On TrueNAS, for example, map all users of the NFS share to the dataset's owner
  (Maproot/Mapall), or give that uid write access to the dataset. Snapshots written earlier by
  root need the same access to be listed and pruned.
- **The chats' folders are read as the harness user.** Claude Code's folder and the other
  harnesses' data live in the harness user's home, with private files (mode 600, e.g. chat
  history). With the option "Read the chats' private files as <harness user>" (Settings → Backups
  → What's included, on by default) those passes start rsync's reading side as the harness user,
  through Ork's existing sudo rule for that user (`rsync -e`), while Ork's user writes the
  snapshot; the exclusions (logins, caches) still apply. If that fails, the pass copies what Ork's
  user can read. Off, or elsewhere (project folders): files a tool created with mode 600 are not
  readable by Ork's user and are left out (the log says so).

## Restore

From **Settings → Backups**, pick a snapshot and a project: Ork copies it into a **new**
project named "<name> (restore <date>)", next to the current one, so nothing is overwritten.
Compare and move what you need.

For a full restore of a server, mount the share and copy the folders back with rsync, keeping
their absolute paths, then reinstall Ork with the same options.

From the command line:

```sh
python3 backup.py run [--force]   # run now (--force: even if not due or disabled)
python3 backup.py test            # check the share
python3 backup.py list            # snapshots on the share
python3 backup.py status
```
