## Notes for {harness_label}

- **Where these rules are:** Ork keeps them in the block at the top of `{project_file}`; your own
  project notes go below the block.
- **Approvals:** never use `--yolo` on this host; dangerous commands need the user's approval.
- **Memory:** the current status goes into `{project_file}` and durable knowledge into the
  knowledgebase, not only into Hermes' memory.
- **Keys:** never write an API key in clear in a file of the project; providers are set with
  `hermes model` by the user.
