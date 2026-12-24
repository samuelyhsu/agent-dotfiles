---
name: dev-task
description: Development tasks beyond a small change; discuss the task into a task record, run it in the main checkout or in a worktree slot beside the repo as the user picks, merge a slot task back into main through checks. Use when starting any development task other than a small change; when any work needs a second checkout, such as an A/B baseline; when the user says 合入 or asks to finish or drop a slot task; or when a slot or its merge is stuck.
---

# Dev task

A **slot** is a long-lived git worktree at `<main checkout>.worktrees/<N>/`, reused task after task. A task's branch and its record share one name.

A small change, as the global instructions define it, goes straight onto `main` in the main checkout, without a record. Every other task has a record and runs where the user picks: in the main checkout or in a slot.

The engine lives in this skill's directory. Run it with the repo (main checkout or slot) as the working directory:

```sh
python <this skill's directory>/scripts/worktree.py <command>
```

`--help` lists the commands. Exit codes: 0 done; 1 error, `main` unchanged; 3 paused, so follow the printed instructions. Read [reference.md](reference.md) when a command fails or waits on a lock, a merge pauses, a slot looks wrong, or the repo needs its own merge checks.

## Task record

`scratch/tasks/<name>/` holds all of a task's process files: logs that back a result, temporary scripts and their output, and `task.md`. It starts in the worktree where the task is discussed and moves with the task into its slot. The repo's `.gitignore` ignores `scratch/`, so the record is never committed or pushed; keep credentials out of it. It stays in the slot after the merge and through later tasks until you delete it.

## Start

1. **Name** the task as soon as the discussion shows it is more than a small change: ASCII kebab-case without `/`, used as both branch and record directory. Propose one if the user gave none, and wait for confirmation.
2. **Record** as you discuss: copy [assets/TASK.md](assets/TASK.md) to `scratch/tasks/<name>/task.md` in the current worktree, and write each goal, acceptance criterion, scope limit and decision into it once the user settles it, with the sources of the facts it rests on. Write no separate spec or plan: write-back and clean-up cover only this record. A task that starts from `docs/todo/` takes over only the goal and criteria it will meet, and links the to-do doc for the rest. Its `审查` line stays `不审` unless the user asks at the start for the task's change to be reviewed; then it names a `/code-review` level from `low` to `max`, `high` when the user named none.
3. **Place** the task once the discussion has settled what to do. Unless the user has already picked, ask them: the main checkout or a slot. Propose the main checkout when it is clean (on `main`, with empty `git status --porcelain`), otherwise a slot, naming what keeps the main checkout from being clean. For the main checkout, go on at step 6.
4. **Take** a slot from the main checkout: `worktree.py take <name>` prints the slot path. On `no idle slot`, ask the user; once they agree, run `add --force`, then `take` again. Each new slot is another full working tree with its own build and caches. On `scratch/ is not ignored`, ask the user whether to add `/scratch/` to `.gitignore` in the main checkout and commit it on `main`; once they agree, do both, then `take` again.
5. **Move** `scratch/tasks/<name>/` to the same path in the slot, then **enter** the slot. Claude Code: `EnterWorktree` with `path` set to the slot (`name` would create a different worktree). Other clients: a new session started in the slot, which reads task.md first.
6. **Confirm**: report where the task runs, its branch and where task.md is, show the user its `目标与验收标准` (goal and acceptance criteria) and `范围与限制` (scope) sections and its `审查` (review) line, and write no code until the user confirms them. Then fill in its `基准提交` (base commit) line with the current `HEAD`, and its `用户确认` line: the date and what was confirmed.

Done when the session works where the task runs (in a slot, on the new branch), task.md holds everything the discussion settled, and the user has confirmed the goal, acceptance criteria, scope and review.

## Work

- Commits go on the task branch, or on `main` for a task in the main checkout. Releases and version bumps happen only on `main`; a task branch only adds entries under `## [Unreleased]` of the changelogs it affects.
- From a slot, read `main` in place (`git log main`): the slot shares the main checkout's refs, and Claude Code refuses git commands that a slot session aims at the main checkout or another worktree.
- For an A/B baseline or any second checkout, run `worktree.py borrow <revision>` in the task slot. In the main checkout append `--for <name>`. Give a small change its own unused name. Use the printed path and verify its HEAD. The engine reuses a safe idle slot or adds a temporary one automatically, outside the permanent slot limit. Reconfigure reused builds and keep results in the task record or your own `scratch/`.
- Keep task.md current as you go: progress, decisions, failed attempts, and each verification result with the commit it ran against, or the commit plus uncommitted changes.
- When the goal, acceptance criteria or scope must change, get the user's confirmation first, then change task.md, its `用户确认` line included, and the code.

## Finish

1. **Verify** where the task runs, against task.md's acceptance criteria and the repo's completion criteria (its AGENTS.md). Record each result in task.md, with the reason for any check that did not run.
2. **Write back** every constraint, decision with its reason, and gotcha in task.md that outlives the task, into the repo's docs, comments or tests per the documentation layers, and delete what the task finished from `docs/todo/`. Done when deleting `scratch/tasks/<name>/` loses nothing still needed.
3. **Review**, when task.md's `审查` line names a level, the task's whole change since its base commit: committed, uncommitted and untracked. First run `git add -N` on the task's untracked files, so that diffs show them; once the review has run, `git reset -- <those files>` returns them to untracked.
   - Claude Code: invoke the code-review skill with that level and the target `<base commit>...HEAD`, without `--fix`.
   - Codex: spawn a subagent told to use `$review-agent` on the change since the base commit.
   - A client with neither (Antigravity): skip this step, and list the review under what was not verified.

   Check every finding against the code yourself. Fix a real one inside the task's scope, then rerun the verification and redo the write-back it affects; record one outside the scope in `docs/todo/`; for a false one, write down the evidence. Review once: the fixes are not reviewed again. Done when task.md records every finding and what became of it.
4. **Report** to the user, who decides from this alone whether to merge:
   - each acceptance criterion with its result and evidence;
   - each review finding and what became of it, with the evidence for each one judged false;
   - what behaves differently now;
   - docs changed, and for each doc that describes changed code but stays as it is, why it still holds;
   - every departure from what `用户确认` covers;
   - what was not verified, and the risks.
5. **Merge** a slot task when the user says 合入: commit what is still uncommitted on the task branch, then in the slot run `worktree.py merge -m "merge(<scope>): <what this task achieved>" -m "<acceptance results and what was not verified>"`, with a scope the branch's commits use. A branch that changes code listed under `code:` in a doc's front matter must change that doc too, or the merge refuses before it starts; for a doc that still holds, add `--docs-unchanged "<doc>: <why it still holds>"`. On exit 3, resolve what it printed, then `merge --continue -m "<how you resolved it>"`, or `merge --abort`. A successful merge also releases the slots the task borrowed. When it warns that one is still borrowed, look at what it lists, save what is needed, then run the printed `release` command.
6. **Return borrowed slots.** In the main checkout, including for small changes, run `worktree.py release --for <name>` when the comparison is done or the task stops, even if nothing is committed. In a task slot run `worktree.py release` if finished early or cancelling. A successful merge handles any remaining borrows. On interruption, check `status` and resume the recorded task or release its borrows. Preserve the record while a release needs attention. Use `--discard` only if the user agreed to discard the listed work across all the task's borrows.
7. **Clean up** `scratch/tasks/<name>/` after the merge or main-checkout commit and successful return. To drop a slot task, first confirm the loss of its uncommitted changes with the user and return the borrows. Then in the slot run `git switch --discard-changes --detach main`, `git clean -fd` (keeps ignored `scratch/`) and `git branch -D <name>`. Delete the record and check that `worktree.py status` shows the slot idle.
