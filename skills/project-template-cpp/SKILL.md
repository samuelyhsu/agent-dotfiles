---
name: project-template-cpp
description: Create a C or C++ project from a user-selected Git template, sync an existing project with its template, or adopt selected build, dependency or packaging changes from it.
---

# C/C++ project templates

Use the template's own docs and files to identify its setup, layout and supported build tools. Keep project-specific decisions in the target repo. The ai-project-setup skill handles formatting, linting, pre-commit, editor settings and the agent workflow.

## New project

1. Ask together for any missing inputs: template URL or local Git path, project name and parent directory, language, initial targets, license and copyright holder. Use the template's default branch unless the user specifies another.
2. Clone with `git clone --origin template --recurse-submodules -- <source> <dir>`. For a specific branch insert `--branch <branch>` before `--`. Use an absolute path for a local source. Keep the Git history and the `template` remote for later syncs.
3. Follow the template's instantiation instructions. Adapt names, build targets, tests, package metadata and examples to the requested project where applicable. Preserve applicable license notices. If the project follows a non-default template branch, document the branch in the target repo for future syncs.
4. Follow the documented setup and run the project's completion checks, including its build and tests where available. Report the template revision, changes, results and any missing checks. Publish only on explicit request.

## Sync

Read [sync.md](sync.md) for a full sync or a selected area of an existing project.
