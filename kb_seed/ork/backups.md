# Network and backups

- Ork is reached at `{ork_url}` (usually through a reverse proxy with TLS); everything is behind
  a login. The knowledgebase API answers on the Ork host and on its tailnet address, if any
  (`{kb_url}`).
- When backups are configured (Settings → Backups), Ork takes periodic rsync snapshots to an NFS
  share (e.g. a NAS): projects, Ork's database, the vault key, the chat tools' data, system
  configuration. Virtual environments and `node_modules` are skipped (keep `requirements.txt` /
  `package.json` current). Restore from the same page.
