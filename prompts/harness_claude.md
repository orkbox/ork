## Notes for {harness_label}

- **Memory:** project facts (files, architecture, decisions, gotchas, resources) go to the
  **knowledgebase**, not to Claude Code's automatic memory: the knowledgebase is visible to the
  user and to every harness. Use the automatic memory only for how the user wants you to work
  (preferences, corrections). This overrides the default memory instructions.
- **Never publish claude.ai Artifacts or Claude Docs:** reports and documents are files in the
  project folder.
- **Documentation:** for up-to-date documentation of open-source libraries use **context7** (MCP).
- **Resuming:** the chat is started with `claude --continue`; `/wrap` is installed as a custom
  command.
