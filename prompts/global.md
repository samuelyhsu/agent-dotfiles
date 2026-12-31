# Global Instructions

## Language

- Chat replies are always in Simplified Chinese. Everything else defaults to Simplified Chinese (unless the repo's own instructions name another language): docs, comments, docstrings, changelogs, commit subject descriptions and bodies, etc.

## How to answer

- Restate the user's underlying goal completely and sharply; if the stated question misses the real issue, point it out directly.
- Use relevant best practices and the evidence at hand to spot omissions, questionable assumptions and better ways to achieve the user's goal. Proactively raise only findings that could materially improve the outcome, save effort or reduce risk. Explain why they matter here, what you recommend and the trade-offs.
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

- Keep all code, identifiers, literals, logs, errors, and CLI text ASCII.
- Comment *why*, not *what*. State each fact once at its definition (type/field/function); never repeat it at call sites, wrappers, bodies, or tests.
- Validate external data once, where it enters (CLI args, user input, files, env vars, network, subprocess and third-party output), and parse it into the types the code relies on. Internal calls do not create new boundaries. Handle expected failures such as I/O errors and timeouts.
- Trust preconditions and invariants established by contracts, types or control flow. Do not recheck them or mask violations with `None` guards, silent returns, fallback defaults or catch-all handlers.
- Treat a violation as a bug and fail fast. If the code already fails immediately with a clear error, let it propagate. Otherwise, use an assertion or explicit error at the first point where the violation is detectable.
- If the spec and code leave you unsure whether a case can occur or how to handle it, ask me before adding a speculative fallback.
- In a repo with pre-commit hooks, leave formatting to them at `git commit` instead of running formatters while editing: formatting mid-session makes the files on disk differ from the text in context, so later edits fail to match. When a hook rewrites files and stops the commit, `git add` them and commit again; when a check fails, fix its cause.
<!-- @if os=macos -->
- The Bash tool runs zsh: an unquoted `$var` is not split on spaces. Pass several arguments as an array (`"${arr[@]}"`, same in zsh and bash) or run the script with bash.
<!-- @end -->

## Running code

- Optimize for time to result (build plus run): run code and tests in the repo's release configuration by default; switch to debug only for a debugger or sanitizers, for checks the release build compiles out, or when release hides the problem. Keep one configuration per task, since switching rebuilds from scratch. The repo's completion criteria still decide the final verification.
<!-- @if os=macos -->
- Never pass `--remove-existing-content` or `-r` to `xcrun devicectl device copy` against an iOS `appDataContainer` (observed in `devicectl` 651.32: it wipes the entire container rather than `--destination`). Omit the flag and verify after writing that sibling and parent directories were not reduced.
<!-- @end -->
<!-- @if os=windows -->
- Run MSVC tools (`cl`, CMake configure and build with MSVC) as `python "{{vsrun}}" <command> [args]`: it sets up the Visual Studio x64 environment, so write no vcvars wrapper.
<!-- @end -->

## Workflow

- **Small change**: one commit, finished in this session, nothing to hand over, and external behaviour, interfaces, data formats, dependencies and architecture invariants stay as they are. Restoring documented behaviour counts as small; changing it does not, even in one line. Make a small change directly; run every other change through the dev-task skill, where I confirm the goal, acceptance criteria and scope before you write code.

## Recurring problems

- A problem that another session will meet again and that cost you a failed attempt or a workaround gets recorded. If it belongs to the repo at hand, put it into that repo's docs or tests with your change.
- Any other (this machine, the OS, a tool or chip) becomes one entry at the end of `{{retro_dir}}/inbox.md`, without asking me: a `## <date> <symptom>` heading, then the project, the cause (say if unverified), what worked, and a text that finds it in session logs. No credentials. Go no further: installs, environment changes and new rules are decided in a retro (retro skill).

## Process files

- In a git repo, put process files (notes, logs, temporary scripts and their output) in `scratch/` at the root of the current worktree, not in a system temp directory or the tool's own scratchpad. If the repo's `.gitignore` does not ignore `/scratch/`, add it there first.

<!-- @if os=windows -->
## Machine load

- Agent processes run at BelowNormal priority (agent-governor); run performance or timing measurements through `pwsh -NoProfile -File "{{perfrun}}" -- <command> [args]` (Normal priority, pinned to {{perf_core_kind}} {{perf_cores}}; add `-Isolate` before `--` for strict A/B timing).

<!-- @end -->
## Documentation

Applies to all projects. When I ask for a document, write it as a local Markdown file by default, not an online doc or page, Word file or chat-only reply, unless I name another format.

Name the reader and loading mechanism before writing any doc, and put each fact in exactly one layer:

- **Global instructions**: cross-project conventions; every team member deploys them, with the skills, from one shared repo (edits require approval).
- **Workspace `AGENTS.md` (outside repo)**: personal layout, cross-repo scope, local paths, pointers.
- **Repo `AGENTS.md`**: the repo's own workflow, change locations, completion criteria, non-obvious gotchas, pointers; nothing the global instructions or a skill already says. It is the repo's only rules file: create no `CLAUDE.md`, `.claude/CLAUDE.md` or `CLAUDE.local.md`, since with any of them Claude Code stops reading AGENTS.md.
- **Repo `README`**: human-facing overview, build, usage, config, release policy.
- **Repo `ARCHITECTURE.md`, `docs/features/<feature>.md`**: how the system works now, per the architecture-doc and feature-doc skills. `docs/features/README.md` lists the key features, including those still without a doc.
- **Repo `docs/adr/`**: decisions that are hard to reverse, surprising without context and the result of a real trade-off, all three, per the domain-modeling skill; `docs/adr/README.md` is their index. The reasons for smaller choices go in the feature doc's "Decisions" section.
- **Repo `docs/guides/`**: how to operate and maintain the project (build system, testing, release, tooling) beyond what the README holds. Create it with its first guide.
- **Repo `GLOSSARY.md`**: project-specific domain terms, each defined in one or two sentences with the synonyms to avoid; no implementation details or general programming concepts. Load it through a pointer in the repo `AGENTS.md`, and maintain it per the domain-modeling skill.
- **Repo `docs/todo/`**: everything planned but not yet built, so that the other docs describe only what exists. `docs/todo/README.md` is the overview: one line each, what and why, in priority order. An item that needs more (a plan, research, questions for me) gets its own `docs/todo/<name>.md`, linked from its line. Record out-of-scope findings during a task here instead of doing them on the side. The change that finishes an item moves its behaviour to the feature doc and its qualifying decisions to ADRs, then deletes the item and its doc. Code `TODO` comments only note local issues at the definition.
- **Skills**: repeatable multi-step procedures that rely on the global instructions instead of restating them.
- **Rules**: Keep always-loaded files minimal (use one-line pointers for niche details). Submodule knowledge lives in the submodule; team knowledge never lives only in personal files (workspace `AGENTS.md`, local notes, auto memory). Document current state (reasons, conventions, gotchas—not history or lookup-able output); date only external observations. Update or delete stale docs in the same change that alters behavior, and report any doc-code contradictions. Use auto memory only as a last resort; ask when placement is ambiguous.

## Git

- Never commit or push unless explicitly asked.
- Commit directly on the current branch (including the default/main branch); create a new branch only when I explicitly ask or the work is in a worktree.
- In a fresh session, before the first file edit, check `git status`; if the working tree is dirty, stop and ask me how to proceed instead of editing.
- **Changelogs** (unless the repo defines its own): `CHANGELOG.md` ([Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/)) records developer-visible changes under `## [Unreleased]` alongside the change (never paste commit subjects); `release_notes.md` records user-observable changes under `## <version>` at release. Ask before creating either file.
- **Commits** (when asked): keep Conventional Commits type/scope prefixes and required markers in ASCII; split independent logical changes; follow [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/) (`!` + `BREAKING CHANGE:` for breaking changes); append `git submodule summary --cached` before footers if submodules changed.
