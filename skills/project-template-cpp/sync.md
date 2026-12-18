# Sync a project with the template

A sync lands as one merge commit whose second parent is `template/main`: the picked template changes go in, and the next sync starts from there. Where the template and the project's own conventions conflict, the user decides.

1. **Fetch**: the working tree must be clean, whenever the sync runs; otherwise stop and ask: `git merge --abort` cannot always restore uncommitted changes, and step 6 deletes the untracked files `git status` shows. Add the `template` remote if missing, or set its URL if it differs from the one in SKILL.md, then `git fetch template`. The base is `git merge-base HEAD template/main`; no output means the project has never synced.
2. **Change list**: everything the template has that the project lacks, grouped by area: build (CMakeLists, presets, `cmake/`, the build docs), dependencies (vcpkg submodule and manifest), packaging and release (zip packaging, per-app version and CHANGELOG). Limit it to the areas the user named, if any.
   - Code quality and the agent workflow (formatter and linter configs, pre-commit, editor settings, AGENTS.md, `tools/worktree_config.py`, project skills) come from the ai-project-setup skill, not from the template: leave those files out, except template-specific entries inside them that belong to an area above, such as the `vcpkg-baseline` local hook in `.pre-commit-config.yaml`.
   - With a base: `git diff <base> template/main`. For each area the user named, also compare the project's files in it against `template/main`: the merge of an earlier sync recorded the whole template commit, so what that sync declined or left out of its areas is no longer in the diff.
   - Without: compare the project against the whole template, area by area.

   The template's example code (step 3 of its README's "用模板创建新项目") syncs only as a pattern the project's own modules and apps follow, such as how an app declares its version.

   Each item states: what the template does and why (its commit message or docs), what the project does now, the proposed change, and the side effects: vcpkg dependency versions moving, an app's runtime behavior changing (asserts kept in Release, for one).

   Done when every hunk of the diff (with a base) or every template file outside the example code (without) is an item or marked as already matching.
3. **Stop**: present the list. The user picks the items and settles each conflict with the project's conventions.
4. **Merge**: `git merge --no-commit -s ours template/main`, adding `--allow-unrelated-histories` when there is no base. This records the link without touching files; apply the picked items on top:
   - A file the project left unchanged since the base (`git diff --quiet <base> HEAD -- <path>`) whose hunks were all picked: `git checkout template/main -- <path>`, or `git rm <path>` when the template deleted it. With only some hunks picked, apply just those.
   - A file the project changed: 3-way merge with `git merge-file`, using the base and template versions from `git show`; with no base, edit by hand.
   - vcpkg: check out the template's submodule commit in `vcpkg/` and set `builtin-baseline` to it.
   - Update the project's docs and app CHANGELOGs as its AGENTS.md requires.
5. **Done** when the project's completion criteria pass (its AGENTS.md; the template's when it has none) and `git status` shows only the picked items.
6. **Stop** and report the items taken and declined. Propose the message `chore: sync with project_template_cpp <short sha>`, with those two lists in the body. Until it is committed, `git merge --abort` undoes the tracked changes, `git submodule update --init --recursive` puts `vcpkg/` back, and the untracked files the sync created (`git status`) are deleted by hand. Then offer the ai-project-setup skill for code quality and the agent workflow.
