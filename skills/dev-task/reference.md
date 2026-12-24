# Dev task reference

The engine is `scripts/worktree.py` in this skill's directory; `--help` lists its commands.

## Slot states

`status` prints `main`, the merge lock holder, then each slot: state, clean or dirty, branch, commits ahead and behind `main`, and who borrowed it.

- **idle**: detached HEAD, clean, unlocked, not merging, not borrowed. A new slot and a slot after a successful merge or a release are idle; `take` and `borrow` reuse only these.
- **borrowed**: holds another revision for a task (below).
- **busy**: on a branch, or with changes.
- **merging**: a merge is in progress or paused here.

It also flags worktrees that are missing on disk (`git worktree prune`) and worktrees outside the slots directory.

## Borrowed slots

`borrow <revision>` checks out a detached commit. A short local branch name wins over a tag of the same name, including in `main~1`. Use `refs/tags/<name>` for the tag or a commit SHA for a fixed baseline.

- Borrow from the owning task slot. In the main checkout use `--for <name>`. One task may borrow multiple slots. An outstanding borrow reserves its task name against a new `take`. Use the same name for the same task only.
- The engine skips unsafe slots, including ones where a checkout would follow a junction, overwrite an ignored file or require a submodule revision it cannot inspect. If none qualifies, a temporary slot is added without using a permanent slot allowance.
- `release` returns the task's permanent slots to `main` and removes its temporary slots. Temporary files, including ignored data and `scratch/`, disappear with the slot. Permanent slots keep caches. If the new ignore rules expose an old cache, move it aside and retry.
- A failed return exits 1 and lists what to resolve. Save edits, new non-ignored files and local commits first, including those in submodules. `--discard` applies to every borrow of that task. It does not bypass Git locks, damaged records or a changed directory identity.
- Close programs using the slot on Windows. For a Git lock, verify why the owner locked it before unlocking. Retry the same release after fixing the problem. It also finishes interrupted removals recorded for that task. An unrecognized `.removing-*` directory requires manual inspection.
- `status` flags an absent task branch and main-checkout record. If the task is over, check its files and run `release --for <name>` before reusing the name. Missing, mismatched or older borrow records block automatic reuse. Preserve the directory and verify its contents and Git registration before recovering the pair of files (`worktree-borrow.json` and `worktree-borrow.owner`).

## Merge

1. **Before anything changes** (exit 1 here leaves everything as it was): run in a slot, on its task branch, clean, with commits `main` lacks; the title matches `merge(<scope>): <text>`, with a scope one of the branch's commits uses (any scope when none has one); the docs pass the doc gate (below); the main checkout is on `main` with no uncommitted changes to tracked files; every selected check finds its tools.
2. Takes the merge lock, detaches the slot at `main`, runs `git merge --no-ff --no-commit <branch>`.
3. **Pauses** with exit 3, keeping the work in the slot, when: files conflict; unstaged changes or untracked files remain after resolving; or lines the branch added under `## [Unreleased]` of a `CHANGELOG.md` it changed (the root one or an app's own) landed under a version `main` released after the branch started (move them back under `[Unreleased]`, then `git add`). The merge lock stays with the paused slot after the process exits, and other merges wait. `--continue` refuses when `main` moved since the merge started, or when the merge in progress is no longer this branch into that `main`: `--abort`, then merge again.
4. Commits the merge with trailers `Merge-Check:` (the checks run), `Conflicts:` (if any) and one `Docs-Unchanged:` per `--docs-unchanged`, then runs the checks against that commit.
5. **Fails** with exit 1 when a check fails or leaves changes, when the main checkout cannot get a submodule commit the merge needs (one committed in the slot and not pushed is fetched from the slot), or when fast-forwarding would overwrite a file the main checkout ignores: `main` is unchanged, the slot is back on its branch, the lock is released. When something in the slot blocks the way back to the branch, the slot stays merging: clean it up (`git status`), then `--abort`.
6. **Succeeds** when the main checkout fast-forwards to the merge commit. The engine returns the borrows, frees the task slot and deletes the branch. A return warning leaves the merge in place. Follow the printed recovery instructions and keep the task record until cleanup succeeds.

## Doc gate

Covers every tracked `.md` file whose front matter has a `code:` list, one path or glob per line (git's `:(glob)` pathspecs: `**` spans directories, a directory covers everything under it). When the branch changes a path on the list, moves and deletions included, but not the doc, `merge` prints the doc with those paths and exits 1. Either update the doc and commit it on the branch, or pass `--docs-unchanged "<doc>: <reason>"` for each doc that still holds, with the path as printed.

It compares only what the branch changed, and only a slot's merge runs it: commits made straight on `main` are not checked, nor is code no doc lists.

## Merge checks

Selected from the paths the merge changes relative to `main`, with a rename counted as delete plus add (moving a file out of a checked path still triggers that check), run in this order:

1. `pre-commit run --from-ref <main> --to-ref <merge>`, when the repo has `.pre-commit-config.yaml`.
2. The repo's own checks, when it defines them (below).

## Repo checks

The only thing a repo can customize. Optional: `tools/worktree_config.py` in the repo defines `select_project_checks(here, paths)`, which gets the slot root and the changed paths and returns the `Check`s to run. `check_env` runs before the merge starts, so a missing tool fails before anything changes; `commands` run in the slot after the merge commit, as a list of argv lists or a callable taking `(here, main_tip, commit)` that returns one:

```python
import shutil

from worktree import Check, Die


def require_cargo():
    if not shutil.which("cargo"):
        raise Die("cargo is not installed")


def select_project_checks(here, paths):
    if not any(p.startswith("src/") or p == "Cargo.toml" for p in paths):
        return []
    return [Check(name="cargo test", commands=[["cargo", "test"]], check_env=require_cargo)]
```

`merge` reads the file from the merge result, so a branch's change to it applies to its own merge; a file that fails to load fails the merge at once with exit 1.

## Locks

`worktree-take.lock` and `worktree-merge.lock` sit in the git common directory and hold `pid|since|slot`. A command waiting on one prints the holder and when deleting it is safe. Delete a merge lock only when its pid is gone and `status` does not show its slot as merging; a reused pid can make a dead holder look alive.

## Limits

- The repo needs a local `main` branch: slots branch from it and merge into it.
- Slot paths are longer than the main checkout's by `.worktrees/<N>`: keep the main checkout's path short for toolchains with path-length limits.
- Task records stay on this machine: a hand-over to another machine copies `scratch/tasks/<name>/` by hand.
- Never delete a slot with `git worktree remove` while it contains a directory junction: on Windows git deletes the files in the junction's target, with or without `--force` (tested 2026-12-23, git 2.51.2.windows.1). Delete the junctions first (`cmd /c rmdir <junction>`). `release` removes only the links themselves.
- New slots, temporary ones included, clone their submodules from the remotes; `take`, `borrow`, `release` and `merge` keep them in step. A submodule the main checkout has not initialized is cloned from its remote after the merge, so its new commits must be pushed first.
- `take`, `add`, `borrow`, `release` and `merge` write outside the working directory (the slots directory beside the repo, the git directory), so a sandboxed client may need approval to run them (inferred, not tested).
- Claude Code (observed 2026-12-15, 2.1.346, headless): entering a slot with `EnterWorktree` `path` from the main checkout asks for confirmation. A session already inside a worktree can switch only to worktrees under `.claude/worktrees/`, so moving to another slot takes a new session started there.
- Claude Code (tested 2026-12-18, 2.1.352, headless): that confirmation comes for every path outside the repo's `.claude/worktrees/`, so it is the cost of keeping slots beside the repo. A PreToolUse hook returning `allow` does not skip it, nor does a junction under `.claude/worktrees/` pointing at a slot (the path is resolved first). Per the [docs](https://code.claude.com/docs/en/worktrees), permission rules and "don't ask again" do not skip it either; only `bypassPermissions` mode does.
