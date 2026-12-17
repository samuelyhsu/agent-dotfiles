---
name: project-template-cpp
description: Create a C/C++ project from project_template_cpp, or sync an existing C/C++ project with it. Use when starting a new C or C++ project; when asked to sync, upgrade or align a project with the template; or when adding CMake presets, vcpkg or zip packaging to a C/C++ project.
---

# project_template_cpp

The template is `https://github.com/samuelyhsu/project_template_cpp.git` (default branch `main`). Its conventions live in its own files; read them there: README.md for setup and instantiation, AGENTS.md for where changes go and the completion criteria, ARCHITECTURE.md and `docs/` for the reasons.

This skill covers the C/C++ engineering: CMake presets, vcpkg, packaging, the module and app layout. Formatters, linters, pre-commit, editor settings, AGENTS.md and the agent workflow belong to the ai-project-setup skill.

**History link**: every project shares git history with the template through a remote named `template`. `git merge-base HEAD template/main` is the template commit the project last synced to, so each sync handles only what changed since. A new project gets the link by being cloned; an existing one gets it at its first sync.

## New project

1. **Ask** in one round: project name; parent directory (keep it short on Windows, see the template's `docs/features/build-system.md`); license and copyright holder; the first library module and app names, and whether each is C or C++.
2. **Clone**: `git clone --recursive https://github.com/samuelyhsu/project_template_cpp.git <dir>`, then `git remote rename origin template`.
3. **Instantiate** following steps 2–4 of the template README's "用模板创建新项目". The user's first module, its test and the first app replace the examples, so the build and tests pass from day one. Each new app gets a `CHANGELOG.md` shaped like the example apps', with its first entry under `[Unreleased]`.
4. **Set up** per the README's "首次准备".
5. **Done** when the new project's AGENTS.md completion criteria pass on this machine's preset.
6. **Stop** and report. Then, each only when the user says so: commit; create the GitHub repo (`gh repo create <name> --private|--public --source <dir> --remote origin`); push.

## Sync

Read [sync.md](sync.md) to sync an existing project with the template, or to add part of the template's tooling to it.
