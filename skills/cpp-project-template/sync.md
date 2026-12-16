# Sync a project with the template

A sync lands as one merge commit whose second parent is `template/main`: the picked template changes go in, and the next sync starts from there. Where the template and the project's own conventions conflict, the user decides.

1. **Fetch**: the working tree must be clean; otherwise stop and ask. Add the `template` remote if missing (URL in SKILL.md), then `git fetch template`. The base is `git merge-base HEAD template/main`; no output means the project has never synced.
2. **Change list**: everything the template has that the project lacks, grouped by area: build (CMakeLists, presets, `cmake/`), dependencies (vcpkg submodule and manifest), code quality (formatters, clang-tidy, pre-commit, editor settings), agent docs and workflow (AGENTS.md, ARCHITECTURE.md, `docs/`, `.agents/`, `.claude/`, `tools/worktree.py`), packaging and release (zip packaging, per-app version and CHANGELOG). Limit it to the areas the user named, if any.
   - With a base: `git diff <base> template/main`.
   - Without: compare the project against the whole template, area by area.

   The template's example code (step 3 of its README's "用模板创建新项目") syncs only as a pattern the project's own modules and apps follow, such as how an app declares its version.

   Each item states: what the template does and why (its commit message or docs), what the project does now, the proposed change, and the side effects: a whole-codebase reformat, vcpkg dependency versions moving, an app's runtime behavior changing (asserts kept in Release, for one).

   Done when every hunk of the diff (with a base) or every template file outside the example code (without) is an item or marked as already matching.
3. **Stop**: present the list. The user picks the items and settles each conflict with the project's conventions.
4. **Merge**: `git merge --no-commit -s ours template/main`, adding `--allow-unrelated-histories` when there is no base. This records the link without touching files; apply the picked items on top:
   - A file the project left unchanged since the base (`git diff --quiet <base> HEAD -- <path>`): `git checkout template/main -- <path>`, or `git rm <path>` when the template deleted it.
   - A file the project changed: 3-way merge with `git merge-file`, using the base and template versions from `git show`; with no base, edit by hand.
   - vcpkg: check out the template's submodule commit in `vcpkg/` and set `builtin-baseline` to it.
   - Symlinks: before checking out `.claude/skills` (a symlink to `../.agents/skills`), confirm `git config core.symlinks` is not `false`; otherwise it lands as a text file holding the target path.
   - Hook: once `.pre-commit-config.yaml` is in the tree, run `pre-commit install`, so the merge and every later commit pass through the hooks. The hook lives in `.git/`, so each clone installs it once.
   - New formatter rules: the whole-codebase reformat is a separate commit after the merge.
   - Update the project's docs and app CHANGELOGs as its AGENTS.md requires.
5. **Done** when the project's completion criteria pass (its AGENTS.md; the template's when it has none), the file at `git rev-parse --git-path hooks/pre-commit` exists, and `git status` shows only the picked items.
6. **Stop** and report the items taken and declined. Propose the message `chore: sync with cpp_project_template <short sha>`, with those two lists in the body. Commit only when the user says so; until then `git merge --abort` undoes the whole sync.
