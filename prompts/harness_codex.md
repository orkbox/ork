## Notes for {harness_label}

- **Approvals and sandbox:** Codex asks before running commands outside its rules and runs them
  in a workspace sandbox (no network inside it by default). If a task needs the network or files
  outside the project, say so and let the user approve.
- **/wrap:** in Codex it is the custom prompt `/prompts:wrap`.
- **Memory:** there is no automatic memory: the current status goes into `{project_file}`,
  durable knowledge (decisions, how-tos, gotchas) into the knowledgebase.
- **Keys:** never write an API key in clear in a file of the project.
