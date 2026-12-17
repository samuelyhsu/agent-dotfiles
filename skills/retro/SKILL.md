---
name: retro
description: Turn recurring development problems into permanent fixes. Reviews the problem inbox, session logs and tool memories, checks whether earlier fixes held, and proposes root fixes or rules for the user to approve. Use when the user asks for a retro (复盘), answers a retro reminder, or asks what keeps going wrong or wasting time across sessions.
---

# Retro

The goal is that no problem costs twice. A note has to be loaded, read and obeyed in every session; a removed cause needs nothing. So remove the cause where you can, and write a rule only for what is left.

The global instructions' "Recurring problems" section names `inbox.md`. Its folder is the **retro folder**, `../machine.md` from there holds the machine notes, and `../..` is the **dotfiles repo**. Run the script with this skill's directory:

```sh
python <this skill's directory>/scripts/retro.py scan [--since YYYY-MM-DD]
python <this skill's directory>/scripts/retro.py count "<regex>" --since YYYY-MM-DD
```

## Steps

1. **Collect** from four sources:
   - `inbox.md`, one `## ` entry per problem;
   - `scan --since <date of the last retro>` (all logs on the first one): it ranks errors by the number of sessions they came back in. It covers Claude Code and Codex, and Claude Code keeps only about a month of logs;
   - tool memories: each `MEMORY.md` under `~/.claude/projects/*/memory/`, and `~/.codex/memories/memory_summary.md`. The same fact in several projects belongs one layer up;
   - `log.md`: run `count` with each handled problem's signature and the date it was handled.
2. **Judge** each problem before proposing anything:
   - cause: reproduce it or read the official docs; an unverified cause stays marked as such;
   - cost: open an example session. An error that stops nothing is noise however often it shows, and a workaround rewritten in every session is expensive though nothing fails;
   - scope: this machine, the OS, a tool or chip across projects, or one project.

   Drop one-offs and typing slips.
3. **Propose** to the user, most expensive first: evidence, cause, and the first of these that works:
   1. remove it: install a tool, change the environment or a setting;
   2. automate it: a script, a check, a hook, a test;
   3. write a rule, in the narrowest layer below.

   Also propose another kind of fix for each handled problem that came back, and the removal of rules whose cause is gone and of Claude memories a higher layer now covers. Codex manages its own memories: read them only.

   | Scope | Layer |
   | --- | --- |
   | This machine | `machine.md`: one line per entry, 15 lines at most, details in another file it points to |
   | OS | an `os` block in the dotfiles repo's `prompts/global.md` |
   | Tool or chip, across projects | a skill that loads when the tool comes up |
   | One project | that repo's docs or tests |

   A prerequisite every machine needs also goes into `aimgr/prereqs.py`, so that the next machine reports it.
4. **Apply** what the user picked and nothing else. Edits to the dotfiles repo or another repo follow that repo's workflow; deploying and each system change need the user's word.
5. **Verify** each fix by repeating what used to fail.
6. **Record** in `log.md`: a `## YYYY-MM-DD` heading for this retro, then per problem a `### ` heading with the cause, the fix, the date, its `count` before the fix, and a signature: a regex that matches the problem in commands or output and not the fix. Record declined proposals too, so that they come up again only when their cost grows. Then delete the handled entries from `inbox.md`.

Done when every inbox entry and every problem above the line you drew in the scan is fixed, recorded as declined, or left in the inbox with the reason, and `log.md` has today's section. Copy no credentials from logs into any file.
