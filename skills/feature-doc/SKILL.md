---
name: feature-doc
description: Write or audit a feature doc in docs/features/, the page that explains one key feature's behaviour, flow, invariants and the decisions behind it. Use when a key feature has none, when asked to document a feature, when deciding whether a feature deserves its own doc, or to audit an existing one against the code.
---

# Feature doc

The reader is me, owning a feature I did not write line by line: after reading its doc I can say what it does, what must never break, why it is shaped this way and where a change will land, without opening the code. Agents reach it through the feature's link in ARCHITECTURE.md's codemap. One feature, one file: `docs/features/<feature>.md`, named in kebab case after the feature as its users and domain call it.

## Which features get one

A feature earns its own doc when any of these holds:

- it spans modules, or its flow crosses execution contexts (ISR, thread, task, process, device);
- it carries invariants the code does not make obvious;
- it is an algorithm, protocol, state machine or file format;
- it has caused an incident or a regression;
- explaining it to a newcomer takes a whiteboard.

Otherwise code docs at the definitions carry it. When a case is borderline, ask me.

## Shape

Write in the language of the repo's existing docs, else Simplified Chinese. Name modules, files, types and functions so readers can symbol-search them; link to tests and other docs, never to code lines, since those links go stale.

Front matter lists the code the doc describes, as repo-relative paths or globs, one per line. Audits compare against it, and the worktree-task merge refuses a branch that changes this code but not the doc, so list the code that carries the behaviour, not everything it touches:

```yaml
---
code:
  - src/positioning/**
---
```

1. **Purpose**: the problem it solves and its observable behaviour: inputs, outputs, side effects, what users and other systems see.
2. **Entry points and key symbols**: where it starts (API, command, message, interrupt, timer) and the types and functions a reader searches for first.
3. **Flow**: input to output as a sequence or state diagram, naming the execution context and rate wherever they constrain the design.
4. **Invariants and edge cases**: each a rule that must hold, followed by the test that guards it; mark an invariant with no such test `unguarded`.
5. **Configuration**: the parameters that change its behaviour, with units and safe ranges; link where they are defined rather than copying defaults.
6. **Limits**: what it does not handle, and why.
7. **Decisions**: one line per ADR in force that shapes this feature, linking to `docs/adr/`, then the smaller choices, each with its reason.

The rest lives elsewhere: work not built yet in `docs/todo/`, system-wide structure in ARCHITECTURE.md, the reasoning behind a choice in its ADR, per-function behaviour in code docs, build steps in the README, task progress in task files.

## Write

1. **Survey** the code under the feature, its tests, ARCHITECTURE.md, the ADRs and the commits that shaped it; trace every entry point to every output. Done when each section of the shape can be filled from code you read.
2. **Draft** `docs/features/<feature>.md` in the shape above. Every claim traces to code or tests you read.
3. **Decisions**: list the choices the feature embodies, each with its evidence, and mark those that meet the global instructions' ADR criteria as ADR candidates; give a rationale only where code, docs or commit messages state one, and mark any rationale you infer as inferred.
4. **Recall check**: stop and, before I open the draft, ask me to write in a few lines what the feature does and what must never break. Done when I answer or say skip.
5. **Hand over** the draft's path; where my account and the draft disagree, each marked as my gap or the draft's error; a file:line evidence list for its claims (in your reply, outside the doc); the ADR candidates; the `unguarded` invariants; and the questions only I can answer.
6. **Land**, after I confirm: write the ADRs (a retroactive ADR says it documents an existing decision), put the doc in its row of `docs/features/README.md`, and link it from its module in ARCHITECTURE.md's codemap, creating ARCHITECTURE.md with the architecture-doc skill first if the repo has none.

## Audit

Check every claim of the doc against the current code and tests: every `code:` path still exists, every guarding test still exists and still asserts its invariant, nothing unbuilt is described as existing, and no entry point or behaviour under those paths is missing from the doc. Report each stale, wrong or missing claim with its evidence and the edit you propose; apply after I confirm. Done when every section has been checked, not sampled.
