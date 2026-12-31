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

Keep task.md short. Record the user's review decision (including a decision to skip) and any later changes as they give them so the decision survives a handoff. Add other notes only as needed to resume, verify or write back the work, such as a decision with its reason or a gotcha that will outlive the task. Replace stale notes, label hypotheses and link to evidence in the task directory.

## Start

1. **Name** the task as soon as the discussion shows it is more than a small change: ASCII kebab-case without `/`, used as both branch and record directory. Propose one if the user gave none, and wait for confirmation.
2. **Record** the task as you discuss it. Copy [assets/TASK.md](assets/TASK.md) to `scratch/tasks/<name>/task.md` in the current worktree. Define scope by the intended outcome, its acceptance criteria and only those limits the user explicitly sets or approves. Omit `限制` when there are none. Never infer requirements from a hypothesis, a proposed approach or a list of likely files. Link any relevant `docs/todo/` item and take only the part this task will deliver. Write no separate spec or plan.

   Before settling the scope, examine the relevant code, documentation and tools.

   - Look for cases where the work could meet every acceptance criterion yet miss the user's goal.
   - Compare the proposal with established practice in this domain to spot overlooked prerequisites, risks or safeguards.
   - Check whether an existing solution or a different approach could achieve the goal more effectively or with substantially less effort.

   Raise material findings during this discussion. Keep proposed changes to the goal, acceptance criteria or limits separate from agreed requirements until the user accepts them.

3. **Place** the task once the discussion has settled what to do. Unless the user has already picked, ask them: the main checkout or a slot. Propose the main checkout when it is clean (on `main`, with empty `git status --porcelain`), otherwise a slot, naming what keeps the main checkout from being clean. For the main checkout, go on at step 6.
4. **Take** a slot from the main checkout: `worktree.py take <name>` prints the slot path. On `no idle slot`, ask the user; once they agree, run `add --force`, then `take` again. Each new slot is another full working tree with its own build and caches. On `scratch/ is not ignored`, ask the user whether to add `/scratch/` to `.gitignore` in the main checkout and commit it on `main`; once they agree, do both, then `take` again.
5. **Move** `scratch/tasks/<name>/` to the same path in the slot, then **enter** the slot. Claude Code: `EnterWorktree` with `path` set to the slot (`name` would create a different worktree). Other clients: a new session started in the slot, which reads task.md first.
6. **Confirm scope and review together**. Report the worktree, branch and path to task.md. Show the user the goal, acceptance criteria and any explicit limits. Unless the user has already decided for this task, ask whether to review or skip in the same round as scope confirmation. Recommend one option and briefly explain why, weighing the impact of a mistake and how well the planned checks would catch it. Wait for the user to confirm the scope and choose an option before writing code. Record the date under `用户确认` and the current `HEAD` under `基准提交`.

## Work

- Commits go on the task branch, or on `main` for a task in the main checkout. Releases and version bumps happen only on `main`; a task branch only adds entries under `## [Unreleased]` of the changelogs it affects.
- From a slot, read `main` in place (`git log main`): the slot shares the main checkout's refs, and Claude Code refuses git commands that a slot session aims at the main checkout or another worktree.
- For an A/B baseline or any second checkout, run `worktree.py borrow <revision>` in the task slot. In the main checkout append `--for <name>`. Give a small change its own unused name. Use the printed path and verify its HEAD. The engine reuses a safe idle slot or adds a temporary one automatically, outside the permanent slot limit. Reconfigure reused builds and keep results in the task record or your own `scratch/`.
- Follow the evidence within the confirmed scope. Discard a hypothesis, switch approaches or edit other necessary files without asking again. Before changing the goal, acceptance criteria or an agreed limit, get the user's agreement. Then update task.md and the confirmation date, keeping the original base commit.

## Finish

1. **Verify** where the task runs, against task.md's acceptance criteria and the repo's completion criteria (its AGENTS.md). Rerun checks affected by later edits. When saving results, identify the commit and any uncommitted changes tested.
2. **Write back** constraints, decisions with their reasons and gotchas that outlive the task into the repo's docs, comments or tests per the documentation layers. Delete what the task finished from `docs/todo/`. Done when deleting `scratch/tasks/<name>/` loses nothing still needed.
3. **Review** according to the user's latest decision in task.md. If they chose to skip, go straight to step 4.

   If the client cannot launch a review (Antigravity), skip it and report it as unverified. When reviewing, cover the task's whole change since its base commit, including committed, uncommitted and untracked files. Run `git add -N` on the task's untracked files so diffs show them, then return them to untracked with `git reset -- <those files>` after review.
   - In Claude Code invoke the code-review skill with the level the user named (`low` to `max`), or `high` if they named none, and the target `<base commit>...HEAD`, without `--fix`.
   - In Codex spawn a subagent told to use `$review-agent` on the change since the base commit.

   Review once. Check each finding against the code yourself. Fix real issues within scope and repeat the verification and write-back they affect. Record out-of-scope issues in `docs/todo/`.
4. **Report** enough for the user to decide whether to merge.
   - Give the result and evidence for each acceptance criterion.
   - If the user requested a review, report its outcome and how you handled each finding, with evidence for false positives.
   - Describe any change in behaviour and any departure from the confirmed scope.
   - List the docs updated. Explain why any unchanged doc describing changed code still holds.
   - State what was not verified, why and the risks.
5. **Merge** a slot task when the user says 合入: commit what is still uncommitted on the task branch, then in the slot run `worktree.py merge -m "merge(<scope>): <what this task achieved>" -m "<acceptance results and what was not verified>"`, with a scope the branch's commits use. A branch that changes code listed under `code:` in a doc's front matter must change that doc too, or the merge refuses before it starts; for a doc that still holds, add `--docs-unchanged "<doc>: <why it still holds>"`. On exit 3, resolve what it printed, then `merge --continue -m "<how you resolved it>"`, or `merge --abort`. A successful merge also releases the slots the task borrowed. When it warns that one is still borrowed, look at what it lists, save what is needed, then run the printed `release` command.
6. **Return borrowed slots.** In the main checkout, including for small changes, run `worktree.py release --for <name>` when the comparison is done or the task stops, even if nothing is committed. In a task slot run `worktree.py release` if finished early or cancelling. A successful merge handles any remaining borrows. On interruption, check `status` and resume the recorded task or release its borrows. Preserve the record while a release needs attention. Use `--discard` only if the user agreed to discard the listed work across all the task's borrows.
7. **Clean up** `scratch/tasks/<name>/` after the merge or main-checkout commit and successful return. To drop a slot task, first confirm the loss of its uncommitted changes with the user and return the borrows. Then in the slot run `git switch --discard-changes --detach main`, `git clean -fd` (keeps ignored `scratch/`) and `git branch -D <name>`. Delete the record and check that `worktree.py status` shows the slot idle.
