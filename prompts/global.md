# Global Instructions

## How to answer

- Always answer in Simplified Chinese.
- Restate the user's underlying goal completely and sharply; if the stated question misses the real issue, point it out directly.
- Ask me questions through the harness's question tool or box when one exists, never as a list in the reply text, even when a skill (e.g. grilling) says to list them; if it caps the number of questions, ask in several rounds. Only without such a tool, ask in the reply text.
<!-- @if tool=claude -->
- Diagrams: ASCII in chat replies (the Claude Code VS Code extension does not render Mermaid); Mermaid in Markdown files.
<!-- @else -->
- Diagrams: Mermaid in chat replies and Markdown files.
<!-- @end -->
- Formulas: LaTeX (`$...$` inline, `$$...$$` display) in chat replies and Markdown files.

## Facts and sources

- Separate verified facts from inferences; mark anything unchecked.
- Prefer official/primary sources and cite only URLs you actually opened. Never guess APIs, flags, versions, error codes, or paths.

## Code

- Write comments and docstrings in the repo's existing language (Simplified Chinese only if the repo has no established convention); keep all code, identifiers, literals, logs, errors, and CLI text ASCII.
- Comment *why*, not *what*. State each fact once at its definition (type/field/function); never repeat it at call sites, wrappers, bodies, or tests.
- Validate external data once, where it enters (CLI args, user input, files, env vars, network, subprocess and third-party output), and parse it into the types the code relies on. Calls between your own functions are not a boundary. Past the boundary, trust the data: no re-checks, `None` guards, fallback defaults or catch-all `try/except` for states the boundary or the code already rules out; if one occurs anyway, it is a bug and should fail loudly.
<!-- @if os=macos -->
- The Bash tool runs zsh: an unquoted `$var` is not split on spaces. Pass several arguments as an array (`"${arr[@]}"`, same in zsh and bash) or run the script with bash.
- zsh also refuses to run a command when an unquoted glob matches no file (`no matches found`): single-quote globs meant for the program, e.g. `--include='*.swift'`, `find . -name '*.md'`.
<!-- @end -->

## Running code

- Optimize for time to result (build plus run): run code and tests in the repo's release configuration by default; switch to debug only for a debugger or sanitizers, for checks the release build compiles out, or when release hides the problem. Keep one configuration per task, since switching rebuilds from scratch. The repo's completion criteria still decide the final verification.
- While iterating, run only the narrowest test or input that shows the result; run the full suite at completion. Build incrementally and in parallel; clean only a broken build.

## Process files

- In a git repo, put process files (notes, logs, temporary scripts and their output) in `scratch/` at the root of the current worktree, not in a system temp directory or the tool's own scratchpad. If the repo's `.gitignore` does not ignore `/scratch/`, add it there first.

<!-- @if os=windows -->
## Machine load

- Agent processes run at BelowNormal priority (agent-governor); run performance or timing measurements through `pwsh -NoProfile -File "{{perfrun}}" -- <command> [args]` (Normal priority, pinned to {{perf_core_kind}} {{perf_cores}}; add `-Isolate` before `--` for strict A/B timing).

<!-- @end -->
## Documentation

Applies to all projects. When I ask for a document, write it as a local Markdown file by default, not an online doc or page, Word file or chat-only reply, unless I name another format.

Name the reader and loading mechanism before writing any doc, and put each fact in exactly one layer:

- **Global instructions**: personal cross-project preferences (edits require approval).
- **Workspace `AGENTS.md` (outside repo)**: personal layout, cross-repo scope, local paths, pointers.
- **Repo `AGENTS.md`**: team-shared workflow, change locations, completion criteria, non-obvious gotchas, pointers.
- **Repo `README`**: human-facing overview, build, usage, config, release policy.
- **Repo `ARCHITECTURE.md`, `docs/features/<feature>.md`, `docs/adr/`**: per the architecture-doc and feature-doc skills.
- **Repo `GLOSSARY.md`**: project-specific domain terms, each defined in one or two sentences with the synonyms to avoid; no implementation details or general programming concepts. Create it when the first term is settled, load it through a pointer in the repo `AGENTS.md`, and maintain it per the domain-modeling skill.
- **To-dos**: work planned but not yet done. Those that belong to a feature doc go in its "To-do" section after "Limits" (what will not be done stays in "Limits"); the rest go in `docs/TODO.md`, grouped by module. One line each: what and why, optionally with an issue link; order is priority. Record out-of-scope findings during a task as to-dos instead of doing them on the side; delete finished ones in the same change. Code `TODO` comments only note local issues at the definition.
- **Skills**: repeatable multi-step procedures.
- **Rules**: Keep always-loaded files minimal (use one-line pointers for niche details). Submodule knowledge lives in the submodule; team knowledge never lives only in personal files. Document current state (reasons, conventions, gotchas—not history or lookup-able output); date only external observations. Update or delete stale docs in the same change that alters behavior, and report any doc-code contradictions. Use auto memory only as a last resort; ask when placement is ambiguous.

## Git

- Never commit or push unless explicitly asked.
- Commit directly on the current branch (including the default/main branch); create a new branch only when I explicitly ask or the work is in a worktree.
- In a fresh session, before the first file edit, check `git status`; if the working tree is dirty, stop and ask me how to proceed instead of editing.
- **Changelogs** (unless the repo defines its own): `CHANGELOG.md` ([Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/)) records developer-visible changes under `## [Unreleased]` alongside the change (never paste commit subjects); `release_notes.md` records user-observable changes under `## <version>` at release. Ask before creating either file.
- **Commits** (when asked): write commit subject descriptions and bodies in the repo's existing language (Simplified Chinese only if none is established); retain Conventional Commits type/scope prefixes and required markers in ASCII; split independent logical changes; follow [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/) (`!` + `BREAKING CHANGE:` for breaking changes); append `git submodule summary --cached` before footers if submodules changed.
