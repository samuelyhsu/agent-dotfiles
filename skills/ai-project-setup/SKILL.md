---
name: ai-project-setup
description: Adapt a repo, new or existing, to the AI development workflow (AGENTS.md as the rules entry, docs skeleton, pre-commit format gates, worktree merge checks, editor settings, language packs), or bring an adapted repo up to date with this skill. Use when creating a repo; when asked to set up, adapt or upgrade a repo for agents, pre-commit or formatters; or after this skill changed.
---

# AI project setup

Brings a repo to the state this skill's assets describe: AGENTS.md as the one rules file every agent reads, pre-commit hooks that format and check each commit, `tools/worktree_config.py` with the merge checks of the worktree-task skill, editor settings that format on save exactly as the hooks do, a docs skeleton filled from the code so that the user can steer the project without reading it, and a shared project skills directory when the repo has project skills. The same run serves a new repo, an existing one and a repo adapted by an older version of this skill: every run compares the repo against the current assets, and the repo carries no version marker.

## Assets

`assets/base/` applies to every repo; `assets/packs/<pack>/` applies when the repo uses that language ([packs.md](packs.md)). An asset's path is its target path with the leading dot of the first segment dropped (`assets/base/vscode/settings.json` is `.vscode/settings.json`, `assets/packs/cpp/clang-tidy` is `.clang-tidy`), so the assets never act on this skill's own directory. A target file assembles the base asset and each applied pack's asset of the same name, in the order of the table in packs.md.

Asset comments are Chinese. In a repo whose AGENTS.md names another language, translate them when applying, and compare comments by meaning, not bytes, on later runs.

**Style files** (`.editorconfig`, `.markdownlint.jsonc` and each pack's own files: `.ruff.toml`, `.clang-format`, `.clang-tidy`, `.gersemirc`, `biome.jsonc`, `tools/pre-commit/psscriptanalyzer.ps1`) belong to the skill: the assembled assets replace the whole file, except the project values, which the repo keeps: those packs.md names; in `.editorconfig`, a section for a file type no applied pack formats (Metal shaders, say); in `.markdownlint.jsonc`, the setting of a rule the asset does not configure, with a comment saying why the repo's documents need it.

**Mixed files** (`.pre-commit-config.yaml`, `.gitignore`, `.gitattributes`, `.vscode/settings.json`, `.vscode/extensions.json`, `AGENTS.md`, `README.md`, the `docs/*/README.md` indexes) merge entry by entry. Every skill entry is present and equal to its asset; the repo's own entries stay (after the skill's in the config files; in AGENTS.md and README where they read best); an entry of a pack the repo no longer uses goes. An entry is:

| File | Entry |
| --- | --- |
| `.pre-commit-config.yaml` | a hook, keyed by its repo URL and hook id (`local` hooks by hook id), with its comments; the asset's `rev` holds for the whole `repo` block, and the repo's own hooks in that block stay; a top-level key the base asset sets |
| `.gitignore`, `.gitattributes` | a pattern line with the comment above it |
| `.vscode/settings.json` | a top-level key |
| `.vscode/extensions.json` | a recommended extension id |
| `AGENTS.md`, `README.md`, `docs/*/README.md` | a section by heading, and inside it a bullet, table row or paragraph; worded for the repo, so compared by meaning |

A hook whose `rev` in the repo is newer than the asset's keeps the repo's `rev`; report that the assets are behind. A key the repo set on a skill hook where the asset sets none stays, with a comment saying why (an `exclude` for vendored or generated code the formatters must not rewrite, `stages` for hook types the repo installs beyond `pre-commit`), and so does a top-level `exclude`; name each in the change list.

Where the repo already formats or lints the same files another way (a `black` hook, `.prettierrc`, an `.eslintrc` the Biome pack replaces, another markdownlint config), the skill's setup wins: removing the old setup is an item of the change list.

## Steps

1. **Preflight**: `git status --porcelain` is empty; otherwise stop and ask. Check whenever the skill runs, not only at a session's start: `pre-commit run --all-files` stashes nothing, so step 7 would format uncommitted work into the format commit.
2. **Survey**: the languages the repo uses (`git ls-files`, build manifests) and the packs they select; every asset target, classified as missing, equal or different; formatter and linter setups a pack would replace; the legacy parts, CLAUDE.md files, project skills and docs in [reference.md](reference.md); README, AGENTS.md; the language most existing docs, comments and commits are in, and whether AGENTS.md names one; the build, test and lint commands (README, CI, build files). Done when every asset target and every item of reference.md's lists is classified.
3. **Change list**: one item per change, each with what it does, why, and its side effects: files the first full-repo format will rewrite, configs it replaces, tools each developer must install, Windows symlink prerequisites. The docs move and the docs skeleton are an item each. So is the language, on a repo whose existing content is mostly not Chinese and whose AGENTS.md names none: ask the user which one to use from now on. On an adapted repo the list holds only differences; an empty list means the repo is up to date. A repo with no README also needs the one-sentence description its minimal README starts from: ask for it in this round.
4. **Stop**: present the list; the user picks the items and says whether to commit along the way.
5. **Apply** the picked items, the docs items excepted, by the rules above and in [reference.md](reference.md). Ask the user for every fact AGENTS.md or the merge checks need that the repo does not show.
6. **Install** the hook: `pre-commit install --allow-missing-config`. All worktrees share the hook, and without the flag it blocks every commit on a branch that does not have the config yet, `main` before the merge included.
7. **Commit**, when the user asked for commits in step 4, in the repo's commit style. Up to three commits here, before step 8 touches the docs, so that the format commit holds nothing else:
   1. the adaptation (its hooks run on the files it stages);
   2. `pre-commit run --all-files`, repeated until it passes; the files it changed, alone;
   3. that commit's full SHA appended to `.git-blame-ignore-revs` under a comment line naming it.

   Skip 2 and 3 when step 2 changes nothing.
8. **Docs**: the picked docs items, by reference.md's "Docs": the move, then the skeleton, a commit each when the user asked for commits.
9. **Verify**: the completion criteria in AGENTS.md pass; `pre-commit run --all-files` passes without changing a file, run with every new file staged when the adaptation is not committed, since it covers only the files in the index; `git rev-parse --git-path hooks/pre-commit` exists; a fresh survey finds nothing to change. Done when each holds or its failure is in the report.
10. **Report**: items applied and declined, the tools each developer must install, each verification result, and what the skeleton shows is missing: features without a doc, ADR candidates and terms waiting for the user.
