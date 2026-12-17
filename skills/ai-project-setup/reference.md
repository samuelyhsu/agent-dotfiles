# AI project setup reference

## AGENTS.md

The rules file for Codex, Antigravity and Claude Code alike, loaded on every turn: keep only what most tasks need. Sections, in this order:

1. One or two lines on what the repo is, with pointers to README and ARCHITECTURE.md.
2. **完成标准**: the exact commands that decide a change is done, per platform: build, test, and each applied pack's slow check (packs.md); plus the doc and changelog duties the repo has.
3. **改动放哪里**: where each kind of change goes (modules, tests, scripts, dependencies, config), and conventions the layout does not show.
4. **约束**: the base asset's bullets, then the repo's own constraints the code does not make obvious. Where the change list asked for the language, name here the one for docs, comments and commits, Chinese included, or the next run asks again.
5. **按需阅读**: the base asset's pointers, then one line per other doc an agent reads only for some tasks, saying when: GLOSSARY.md and each guide in `docs/guides/` among them. A pointer goes in only with the file it points at.

Draft from the README, CI configs, build manifests, directory layout, an existing AGENTS.md or CLAUDE.md, and CONTRIBUTING. Every statement is a fact the repo shows or the user gave: ask the user for the rest, and write no placeholder.

**CLAUDE.md**: Claude Code reads AGENTS.md only while no `CLAUDE.md`, `.claude/CLAUDE.md` or `CLAUDE.local.md` exists in the working directory or above it. Merge the content of `CLAUDE.md` and `.claude/CLAUDE.md` into AGENTS.md (an `@AGENTS.md` import line carries nothing), then delete them. `CLAUDE.local.md` is one person's untracked notes: show it to the user, who decides where its content goes, then delete it. When one of those files sits above the repo on this machine (a workspace's own), deleting the repo's would hide AGENTS.md from Claude Code: keep, or create, a `CLAUDE.md` holding only `@AGENTS.md`, word the base asset's CLAUDE.md bullet in AGENTS.md to match, and say why in the change list.

## README.md

Merge the base asset's and the applied packs' README sections into the repo's README. Adjust them to the repo:

- The `git config blame.ignoreRevsFile` line goes in only with the commit that creates `.git-blame-ignore-revs`: pointing git at a missing file breaks `git blame`.
- With project skills, add to 首次准备: on Windows, turn on Developer Mode (or get the symlink privilege) and run `git config --global core.symlinks true` before cloning, because `.claude/skills` is a symlink that otherwise checks out as a text file holding its target path; a clone made without them recovers with `git config --unset core.symlinks` then `git checkout -- .claude/skills`.
- A repo with no README gets a minimal one: a title, the user's one-sentence description, then these sections.

## Docs

The global instructions' Documentation section says what each place holds. Setup puts every existing doc in its place, then fills what is missing.

### Move

Classify every Markdown file under `docs/`, and any elsewhere that plays the same part, by what it tells its reader:

| It tells the reader | Goes to |
| --- | --- |
| how the whole system fits together | `ARCHITECTURE.md` |
| how one feature, format or algorithm works now, even when mixed with its original plan | `docs/features/`, plus a to-do item to split out the plan |
| how to build, test, release, debug or maintain | `docs/guides/` |
| what is not built yet, and the research behind it; a to-do list such as `docs/TODO.md`; a To-do section of a feature doc | `docs/todo/` |
| why one option was chosen over others | `docs/adr/` when it meets the ADR criteria, else the feature doc's 决策 section |
| what a term means | `GLOSSARY.md` |

- Show the whole old-to-new table in the change list: the user corrects it there.
- `git mv` each file, then fix every reference to its old path, code comments, configs and scripts included, until `git grep` finds none. The text and the section numbers stay as they are, because code comments cite them.
- Give every moved feature doc, and an ARCHITECTURE.md without one, its `code:` front matter, per the feature-doc and architecture-doc skills.
- A rule of the repo that contradicts this layout (no `docs/adr/`, decisions kept elsewhere) is an item: rewrite it.
- To-dos live in `docs/todo/` only. Where the repo's docs name an issue tracker for them, removing those docs and sections is an item, and so is copying each open issue into `docs/todo/`; closing the issues is the user's to do.

### Skeleton

Fill each file with what the code and the user have settled. Index files come from the base assets.

| File | Filled with |
| --- | --- |
| `ARCHITECTURE.md` | the architecture-doc skill's Write steps, its stop included; what it hands over fills the rows below |
| `docs/features/README.md` | a row for every feature that meets the feature-doc skill's criteria, with its doc or 缺 |
| `docs/adr/README.md` | a row for every ADR, and for every candidate, marked 候选, until the user confirms or drops it |
| `docs/todo/README.md` | an item for every missing feature doc, and everything the move sent here |
| `GLOSSARY.md` | the project-specific terms the code and docs use, defined per the domain-modeling skill; ask the user about every term whose meaning the repo leaves open |

Writing the missing feature docs is later work, one at a time with the feature-doc skill, because each needs the user's review.

A repo with no code yet gets the three indexes, and of the rest only what the user has settled; `docs/todo/README.md` then starts with writing ARCHITECTURE.md once the first modules exist.

On an adapted repo, check only that each file exists, that every doc in `docs/features/`, `docs/adr/` and `docs/todo/` has its row and every row its file, and that every feature doc and ARCHITECTURE.md has `code:` front matter. Whether the content is still true is for the two doc skills' Audit.

## tools/worktree_config.py

The merge checks the worktree-task skill runs before a task branch lands on `main`. Its interface is in the worktree-task skill's reference.md, section "Repo checks". Create it when the repo has build, test or slow-lint commands; a repo with none has no file.

- One `Check` per group of AGENTS.md completion criteria, running the same commands: the criteria are the source, the checks their executable copy. A command that needs an earlier one's output (a linter reading `compile_commands.json`) goes in a later `Check`, whose `commands` callable runs only when that check starts.
- `select_project_checks` returns a check only when the changed paths can affect it: build inputs, not docs.
- `check_env` fails fast, naming what to install or which shell to open, for every tool and environment its commands need (`shutil.which`, a Visual Studio developer environment on Windows).
- Standard library only, plus `from worktree import Check, Die`.
- A file from the old template model keeps only `select_project_checks` and its helpers: the engine reads nothing else (`MAX_SLOTS`, `SLOT_LIMIT_REASON`, `ENABLE_*`, `PYTHON_TEST_PATHS`, `CHANGELOG_PATHS`, `MERGE_TITLE_PATTERN`, `COMMIT_SCOPE_PATTERN`, `CHECK_MERGE_SCOPE` go).

Verify that it loads and selects as intended, from the repo root, with the worktree-task skill's `scripts/` directory:

```sh
python -c "import sys; sys.path[:0] = ['<worktree-task>/scripts', 'tools']; from pathlib import Path; import worktree_config as c; checks = c.select_project_checks(Path.cwd(), ['<a changed path>']); [ch.check_env and ch.check_env() for ch in checks]; print([ch.name for ch in checks])"
```

## Project skills

Codex and Antigravity read project skills from `.agents/skills/`; Claude Code reads only `.claude/skills/`. When the repo has project skills (a `SKILL.md` under `.claude/skills/`, `.agents/skills/` or `.agent/skills/`), move them all to `.agents/skills/<name>/` and make `.claude/skills` a directory symlink to `../.agents/skills`. Link `.claude/skills`, never `.claude/` itself: `claude --worktree` refuses a repo whose `.claude` is a symlink.

- On Windows, check Developer Mode (or the symlink privilege) and `git config core.symlinks` = `true` first; when either is missing, stop and tell the user how to enable it.
- Create the link through git, so the stored target is exactly `../.agents/skills` on every platform:

  ```sh
  git update-index --add --cacheinfo "120000,$(printf '%s' ../.agents/skills | git hash-object -w --stdin),.claude/skills"
  git checkout -- .claude/skills
  ```

- Add to AGENTS.md 改动放哪里: project skills live only in `.agents/skills/<name>/`; `.claude/skills` links to it, and git does not follow the link, so stage paths under `.agents/skills/`.
- A repo without project skills has neither directory: remove a leftover `.claude/skills` link and an empty `.agents/` or `.claude/`.

## Legacy parts

Parts of the old ai_project_template workflow, which the global worktree-task skill replaces. Each one found is an item: delete it, or move what it holds.

- `tools/worktree.py` and its tests (`tools/tests/test_worktree.py`, and `tools/tests/` once nothing else is in it).
- The project skills `task-start` and `task-finish`.
- Task records in `.tasks/<name>/` of the main checkout: move each to `scratch/tasks/<name>/`, then remove `.tasks`. Old slots (`<main checkout>.worktrees/<N>/`) hold a `.tasks` symlink: remove it in each.
- `.gitignore` lines `/.tasks` and `CLAUDE.local.md` with their comments.
- Old `tools/worktree_config.py` keys (above).
- Docs describing the old engine, its commands, `.tasks/` or the `git clean` exclusions for it: rewrite what still holds for the repo (releases only on `main`, for one) and drop the rest, in AGENTS.md, README, ARCHITECTURE.md and `docs/`.
