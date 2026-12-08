---
description: Close the block of work — short status in the project instruction file, durable knowledge in the knowledgebase, commit
---
Close the current block of work of this Ork project, so that a future session (or "New chat")
can pick it up without the user explaining anything again. `{project_file}` is read on every
turn: keep it short. Everything durable goes to the knowledgebase.

1. **Knowledgebase first.** Put what is worth keeping beyond today in the project's pages of
   Ork's knowledgebase (`projects/<slug>/…`, written with `kb.py write`: pages of the
   knowledgebase, not files in the project): decisions with their reason (`projects/<slug>/decisions`, newest
   first, dated), how-tos and runbooks, architecture, gotchas, resources and how to use them.
   Update existing pages rather than creating near-duplicates; keep `projects/<slug>/index`
   listing the pages. No secrets.
2. **Rewrite `## Current status`** in `{project_file}` (create it under the header if it is
   missing; if an equivalent section exists under another name, rewrite that one). At most
   **30 lines**, with today's date: where things stand (results, files with their path), what is
   open / next steps in order, how to resume (run, test, logs). It describes the present:
   items that are done and no longer needed to resume **move to
   `projects/<slug>/status-history`** in the knowledgebase (append, dated), they do not stay.
3. **Check the size:** `wc -c {project_file}`. Above **4 KB**, move the longest sections that are
   not rules (explanations, lists, long command references) to knowledgebase pages and leave a
   one-line link under "Read before working on…". Keep only purpose, status, rules whose
   omission would cause damage, short commands.
4. Make a git commit with a message that summarises the work (`git add -A && git commit -m "..."`).
5. Reply with a 3–5 line summary, the next steps and the new size of `{project_file}`.

$ARGUMENTS
