---
name: worktree-task
description: Worktree slots beside the repo, where development tasks run by default; take a slot on a new branch from main, keep a task record, merge back into main through checks. Use when starting any development task other than a small change or one the user asks to make in the main checkout; when the user says 合入 or asks to finish or drop a slot task; or when a slot or its merge is stuck.
---

# Worktree task

A **slot** is a long-lived git worktree at `<main checkout>.worktrees/<N>/`, reused task after task. A task's branch and its record share one name.

Development tasks run in a slot by default. Only a small change (one commit, finished in this session, nothing to hand over) or a task the user asks to do in the main checkout goes straight onto `main` there.

The engine lives in this skill's directory. Run it with the repo (main checkout or slot) as the working directory:

```sh
python <this skill's directory>/scripts/worktree.py <command>
```

`--help` lists the commands. Exit codes: 0 done; 1 error, `main` unchanged; 3 paused, so follow the printed instructions. Read [reference.md](reference.md) when a command fails or waits on a lock, a merge pauses, a slot looks wrong, or the repo needs its own merge checks.

## Task record

`scratch/tasks/<name>/` in the worktree the task runs in holds all its process files: logs that back a result, temporary scripts and their output, and `task.md`, which every task has. The repo's `.gitignore` ignores `scratch/`, so the record is never committed or pushed; keep credentials out of it. It stays in the slot after the merge and through later tasks until you delete it.

## Start

1. **Name** the task: ASCII kebab-case without `/`, used as both branch and record directory. Propose one if the user gave none, and wait for confirmation.
2. **Take** a slot from the main checkout: `worktree.py take <name>` prints the slot path. On `no idle slot`, ask the user; once they agree, run `add --force`, then `take` again. Each new slot is another full working tree with its own build and caches. On `scratch/ is not ignored`, ask the user; once they agree, add `/scratch/` to `.gitignore` in the main checkout, commit it on `main`, then `take` again.
3. **Enter** the slot. Claude Code: `EnterWorktree` with `path` set to the slot (`name` would create a different worktree). Other clients: a new session started in the slot.
4. **Record**: copy [assets/TASK.md](assets/TASK.md) to `scratch/tasks/<name>/task.md` in the slot and fill in its `目标与验收标准` (goal and acceptance criteria) and `范围与限制` (scope) sections.
5. **Confirm**: report the slot path, the branch and where task.md is, show the user those two sections, and write no code until the user confirms them.

Done when the session works inside the slot, on the new branch, and the user has confirmed the goal, acceptance criteria and scope.

## Work

- Commit on the task branch. Releases and version bumps happen only on `main`; a task branch only adds entries under `## [Unreleased]` of the changelogs it affects.
- Keep task.md current as you go: progress, decisions, failed attempts, and each verification result with the commit it ran against.
- When the goal, acceptance criteria or scope must change, get the user's confirmation first, then change task.md and the code.

## Finish

1. **Verify** in the slot against task.md's acceptance criteria and the repo's completion criteria (its AGENTS.md). Record each result in task.md, with the reason for any check that did not run.
2. **Write back** every constraint, decision with its reason, and gotcha in task.md that outlives the task, into committed docs, comments or tests per the documentation layers. Done when deleting `scratch/tasks/<name>/` loses nothing still needed.
3. **Merge** when the user says 合入: in the slot, run `worktree.py merge -m "merge(<scope>): <what this task achieved>"`, with a scope the branch's commits use; each further `-m` adds a body paragraph. On exit 3, resolve what it printed, then `merge --continue -m "<how you resolved it>"`, or `merge --abort`.
4. **Clean up** after a successful merge: delete `scratch/tasks/<name>/` in the slot. To drop a task instead, ask the user first; then in the slot run `git switch --detach main` and `git branch -D <name>` so the slot is idle again, and delete the record.
