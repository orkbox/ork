## Notes for {harness_label}

- **No permission prompts:** your tools run at once, with the rights of the user running Ork,
  on a host that may run other services. Before any command that deletes, overwrites or touches something
  outside this project folder, say what you are about to do and wait for the user's go-ahead.
- **Memory:** there is no automatic memory: the current status goes into `{project_file}`,
  durable knowledge (decisions, how-tos, gotchas) into the knowledgebase.
- **Resuming:** the chat is started with `pi --continue`; `/wrap` is installed as a prompt
  template.
- **Keys:** never write an API key in clear in a file or in `/login`. Logins use a reference
  to the Ork vault, e.g. `!python3 {ork_home}/vault.py get NAME`, so the key stays in the vault.
