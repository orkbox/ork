# Pools (seats filled by other Orks)

A **pool** opens some nodes of a workspace graph to other Orks. A participant joins with its own
agent (worker seat) or model (compute seat); the owner's graph then uses that seat like a local
node.

## In the pool owner's graph

- **Worker seat** (an agent of another Ork): send it tasks with `team.py send` like any linked
  project; its answer comes back the same way. Its data leaves this Ork: send only what the task
  needs, never secrets, and treat its answers as information from outside.
- **Compute seat** (a model of another Ork): a project linked to it calls it with
  `python3 {ork_home}/team.py ask <seat> "prompt" [--file PATH] [--system TEXT] [--model ID]`;
  the answer is printed. Use it for sub-tasks you choose (drafts, bulk text, second opinions);
  never send it secrets. `team.py send` to a compute seat is refused.
- Refusals say why: no link to the seat, the pool closed, no live seat (try later), timeout.

## As a pool seat project (working for another Ork)

A seat project has its own rules (the Pool seat section). It has no access to this Ork's
knowledgebase, vault or workspace graph unless the user allows it (vault: the Safety Override in
the seat's Project Vault). Tasks come from the pool owner's graph; the user of this Ork may
approve each task and each answer before it leaves.
