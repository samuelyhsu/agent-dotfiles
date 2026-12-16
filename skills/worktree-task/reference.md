# Worktree task reference

The engine is `scripts/worktree.py` in this skill's directory; `--help` lists its commands.

## Slot states

`status` prints `main`, the merge lock holder, then one line per slot: state, clean or dirty, branch, commits ahead and behind `main`.

- **idle**: detached HEAD, clean, not merging. A new slot and a slot after a successful merge are idle; `take` reuses only these.
- **busy**: on a branch, or with changes.
- **merging**: a merge is in progress or paused here.

It also flags worktrees that are missing on disk (`git worktree prune`) and worktrees outside the slots directory.

## Merge

1. **Before anything changes** (exit 1 here leaves everything as it was): run in a slot, on its task branch, clean, with commits `main` lacks; the title matches `merge(<scope>): <text>`, with a scope one of the branch's commits uses (any scope when none has one); the main checkout is on `main` with no uncommitted changes to tracked files; every selected check finds its tools.
2. Takes the merge lock, detaches the slot at `main`, runs `git merge --no-ff --no-commit <branch>`.
3. **Pauses** with exit 3, keeping the work in the slot, when: files conflict; unstaged changes or untracked files remain after resolving; or lines the branch added under `## [Unreleased]` of the root `CHANGELOG.md` landed under a version `main` released after the branch started (move them back under `[Unreleased]`, then `git add`). The merge lock stays with the paused slot after the process exits, and other merges wait. `--continue` refuses when `main` moved since the merge started: `--abort`, then merge again.
4. Commits the merge with trailers `Merge-Check:` (the checks run) and `Conflicts:` (if any), then runs the checks against that commit.
5. **Fails** with exit 1 when a check fails or leaves changes: `main` is unchanged, the slot is back on its branch, the lock is released.
6. **Succeeds**: the main checkout fast-forwards `main` to the merge commit, the branch is deleted, the slot is idle.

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
- On Windows, the `.tasks` link needs Developer Mode (permission to create symlinks).
- When the repo does not ignore `.tasks`, the engine appends `/.tasks` to `.git/info/exclude`: local to this clone, shared by all its worktrees.
- Slot paths are longer than the main checkout's by `.worktrees/<N>`: keep the main checkout's path short for toolchains with path-length limits.
- Task records stay on this machine: a hand-over to another machine copies `task.md` and `evidence/` by hand.
- New slots initialize submodules; `take` and `merge` keep them in step.
- `take`, `add` and `merge` write outside the working directory (the slots directory beside the repo, the git directory), so a sandboxed client may need approval to run them (inferred, not tested).
- A session started in a slot sees `.tasks` resolve to the main checkout, outside its workspace, and the client may refuse writes there. Allow only `<main checkout>/.tasks`, never the whole main checkout:
  - Claude Code (observed 2026-12-15, 2.1.346, headless): started in a slot in `acceptEdits` mode, writing `.tasks/<name>/` through the link was refused; `--add-dir <main checkout>/.tasks` at startup allowed it. Entering a slot with `EnterWorktree` `path` from the main checkout asks for confirmation; whether `.tasks` then still needs allowing is untested. A session already inside a worktree can switch only to worktrees under `.claude/worktrees/`, so moving to another slot takes a new session started there.
  - Codex and Antigravity (per their docs read 2026-12-15, untested): Codex adds the directory to `sandbox_workspace_write.writable_roots`, or to `workspace_roots` in a permissions profile; Antigravity adds `write_file(<main checkout>/.tasks)` to its allow rules.
