---
name: architecture-doc
description: Write or audit a repo's ARCHITECTURE.md, the bird's-eye view of codemap, data flows and invariants. Use when a repo has none, when asked to document a project's architecture, or to audit an existing one against the code.
---

# ARCHITECTURE.md

The reader is me, steering the project without reading its code; agents reach it through a pointer in the repo's AGENTS.md or CLAUDE.md. It holds only facts that rarely change, so it stays true between edits: a country map, not an atlas.

## Shape

Write it at the repo root, in the language of the repo's existing docs, else Simplified Chinese. Name modules, files and types so readers can symbol-search them; link to other docs, never to code lines, since those links go stale.

Front matter lists, under `code:`, only the files whose change can alter the structure: build manifests, module entry points, external interfaces. The worktree-task merge refuses a branch that changes one of them but not this doc, so a list that names ordinary source files fires on every task:

```yaml
---
code:
  - CMakeLists.txt
  - src/*/include/**
---
```

1. **Bird's-eye view**: the problem the system solves, who uses it, and the external systems and devices it talks to, as a C4 system-context diagram.
2. **Codemap**: the coarse modules (C4 containers; components for a single binary), each with its responsibility and its dependencies, as one diagram plus a short paragraph per module that links the module's feature docs in `docs/features/`. It answers "where is the thing that does X".
3. **Data flows**: one C4 dynamic diagram per main flow, input to output, naming the execution context (ISR, thread, task, process) and the rate wherever they constrain the design.
4. **Invariants and boundaries**: the rules every change must keep, including absences ("nothing in X depends on Y"), and the boundaries that enforce them.
5. **Cross-cutting concerns**: whichever of error handling, logging, configuration, persistence, timing and memory budgets this system has.
6. **Decisions**: a link to the index, `docs/adr/README.md`.

Material that changes often or that one lookup shows belongs elsewhere: directory listings and build commands in the README and build files, per-function behaviour in code docs.

## Write

1. **Survey** the README, AGENTS.md / CLAUDE.md, `docs/`, the build manifest, entry points, and the threads, tasks and interrupt handlers; trace each main flow through the code end to end. Done when you can name the module handling every stage of every main flow.
2. **Draft** ARCHITECTURE.md in the shape above. Every claim traces to code you read.
3. **Decisions**: list the architecturally significant choices the code embodies (Nygard's test: structure, non-functional characteristics, dependencies, interfaces, construction techniques). For each, give the evidence, and a rationale only where code, docs or commit messages state one; mark any rationale you infer as inferred. Those that meet the global instructions' ADR criteria are ADR candidates.
4. **Stop** and hand me the draft, a file:line evidence list for its claims (in your reply, outside the doc), the ADR candidates, the features that meet the feature-doc skill's criteria but have no doc, and the questions only I can answer. After I confirm, write the ADRs (a retroactive ADR says it documents an existing decision), list the ADRs in `docs/adr/README.md` and the features in `docs/features/README.md`, and add a one-line pointer to ARCHITECTURE.md in the repo's AGENTS.md or CLAUDE.md.

## Audit

Check every claim of the existing ARCHITECTURE.md against the current code, as in a draft. Report each stale, wrong or missing claim with its evidence and the edit you propose; apply after I confirm. Done when every section has been checked, not sampled.
