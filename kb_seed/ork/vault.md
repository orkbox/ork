# Keys and passwords (vault)

    eval "$(python3 {ork_home}/vault.py env NAME [NAME ...])"   # export into the shell
    python3 {ork_home}/vault.py get NAME                        # print one value
    python3 {ork_home}/vault.py list                            # names assigned to this project
    python3 {ork_home}/vault.py exec NAME [NAME ...] -- cmd     # run cmd with the keys

- **Assignment is required.** An entry is usable by a project only when it is assigned to that
  project in the Vault ("Projects that may use it"; "All projects" = `*`). Run the commands
  inside the project folder: `vault.py` finds the project's token (`.ork/vault-token`) there and
  asks Ork, which refuses entries not assigned to the project and logs every use (Vault
  → Recent use). The same holds for apps installed with `appctl.py --keys`.
- The entries a project may use are listed in its generated project rules (names and labels,
  never values).
- Entries assigned to no project are usable only by Ork itself and from Settings.
- **New secrets go into the vault, not into files:** `python3 {ork_home}/vault.py set NAME
  --label "what it is" --from-file PATH` (or the value on stdin; never as a command-line
  argument), then delete the file. The entry is assigned to the project that created it; that
  project may update it (`set` again) or `vault.py delete NAME`, but not entries made by the user
  or by other projects. The user sees it in the Vault ("created by project …").
- In code read environment variables (`os.environ["OPENAI_API_KEY"]`); never copy values into
  versioned files, units or messages. If a `.env` holds a key that is in the vault, the vault
  wins. To check a value show at most its first/last 4 characters.
- Missing key: ask the user to add or assign it in the Vault (`{ork_url}/#/vault`).
- Pool seat projects never get vault entries, unless the user turns on the Safety Override in
  the seat's Project Vault (named entries only, never "All projects").

## Resources

Machines, local LLMs, remote GPUs and other devices are vault entries without credentials; their
usage notes are generated pages: [[ork/resources/index]].
