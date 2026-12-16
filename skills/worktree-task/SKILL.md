---
name: worktree-task
description: Worktree slots beside the repo for tasks run in parallel, across sessions or handed between agents; take a slot on a new branch from main, keep a task record, merge back into main through checks. Use when starting such a task; when the user says 合入 or asks to finish or drop a slot task; or when a slot or its merge is stuck.
---

# Worktree task

A **slot** is a long-lived git worktree at `<main checkout>.worktrees/<N>/`, reused task after task. A task's branch and its record share one name. Small changes go straight onto `main` in the main checkout; the task's size decides.

The engine lives in this skill's directory. Run it with the repo (main checkout or slot) as the working directory:

```sh
python <this skill's directory>/scripts/worktree.py <command>
```

`--help` lists the commands. Exit codes: 0 done; 1 error, `main` unchanged; 3 paused, so follow the printed instructions. Read [reference.md](reference.md) when a command fails or waits on a lock, a merge pauses, a slot looks wrong, or the repo needs its own merge checks.

## Task record

`.tasks/<name>/` in the main checkout holds `task.md`, `evidence/` (logs that back a result) and `scratch/` (never evidence); each slot reaches it through its `.tasks` link. Create it only when the task spans sessions, is handed over, or the user asks. Git ignores it, so it is never committed and never pushed; keep credentials out of it. In the main checkout, `git clean -x` needs `-e .tasks` and `git clean -X` needs `-e '!.tasks'`, or every task record goes with it.

## Start

1. **Name** the task: ASCII kebab-case without `/`, used as both branch and record directory. Propose one if the user gave none, and wait for confirmation.
2. **Take** a slot from the main checkout: `worktree.py take <name>` prints the slot path. On `no idle slot`, ask the user; once they agree, run `add --force`, then `take` again. Each new slot is another full working tree with its own build and caches.
3. **Record**: when the task needs one, copy [assets/TASK.md](assets/TASK.md) to `.tasks/<name>/task.md` in the main checkout and fill it in.
4. **Enter** the slot. Claude Code: `EnterWorktree` with `path` set to the slot (`name` would create a different worktree). Other clients: a new session started in the slot.
5. **Report** the slot path, the branch, and where task.md is.

Done when the session works inside the slot, on the new branch.

## Work

- Commit on the task branch. Releases and version bumps happen only on `main`; a task branch only adds entries under `## [Unreleased]` of the changelogs it affects.
- Keep task.md current as you go: progress, decisions, failed attempts, and each verification result with the commit it ran against.

## Finish

1. **Verify** in the slot against the repo's completion criteria (its AGENTS.md or CLAUDE.md). Record each result in task.md, with the reason for any check that did not run.
2. **Write back** every constraint, decision with its reason, and gotcha in task.md that outlives the task, into committed docs, comments or tests per the documentation layers. Done when deleting `.tasks/<name>/` loses nothing still needed.
3. **Merge** when the user says 合入: in the slot, run `worktree.py merge -m "merge(<scope>): <what this task achieved>"`, with a scope the branch's commits use; each further `-m` adds a body paragraph. On exit 3, resolve what it printed, then `merge --continue -m "<how you resolved it>"`, or `merge --abort`.
4. **Clean up** after a successful merge: delete `.tasks/<name>/`. To drop a task instead, ask the user first; then in the slot run `git switch --detach main` and `git branch -D <name>` so the slot is idle again, and delete the record.
