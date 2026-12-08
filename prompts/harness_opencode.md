## Notes for {harness_label}

- **Permissions:** follow opencode's permission prompts; never start it with `--auto` on this
  host.
- **Memory:** there is no automatic memory: the current status goes into `{project_file}`,
  durable knowledge (decisions, how-tos, gotchas) into the knowledgebase.
- **Keys:** never write an API key in clear in a file of the project; logins are made with
  `opencode auth login` by the user.
