---
name: jev-tools-filter
description: Turn on, turn off, check or tune jev-tools-filter, the mod that lets TypeSafe's Jev pick which skills and tool servers each request needs and keeps the rest out of the context. Use when the user says a skill or tool was not found or was wrongly hidden, asks why the context is small or what is hidden, wants jev-tools-filter on, off, tested or changed, or mentions 工具篩選、關閉沒用到的工具、節省 context. Not needed to use a hidden tool: every hidden skill is still callable by name.
---

# jev-tools-filter

## What it does

Per session, with no shared settings changed:

1. Six large built-in tools (Artifact, Workflow, ScheduleWakeup, ReportFindings, SendFeedback, ListAgents) load through ToolSearch instead of up front.
2. Before the first reply Jev judges every skill against the request. Where Jev leans to "used" (0.5 or more) a skill keeps its description; between 0.2 and 0.5 it gets one line (what it is and when to use it); below that only its name. Every skill can still be called.
3. A tool server with 20 or more tools is reduced to one searchable line unless Jev scores it 0.2 or more.
   A server listed in `~/.claude/jev-tools-filter/hold.json` (format at the top of `hooks/register.ts`; none by default) is not started at all: no process, tool names or instructions. It is connected when Jev scores a prompt or a subagent's task 0.2 or more for it, when its skill is called or typed, or when ToolSearch asks for it; then it stays for the session (a resumed session gets it at its start). Its instructions block follows the same verdict as its tool names.
4. On each later prompt Jev judges only what is hidden and adds what that prompt needs. What was already sent is never changed, so the prompt cache stays valid.
5. A capability the prompt names is always shown.
6. If Jev fails on a prompt, that turn changes nothing: what is shown stays shown, what is hidden stays hidden (a held server stays off), and Jev is not asked again until the next prompt, which is judged as usual. On the first prompt, with nothing judged yet, the rule with no Jev applies: skills by name only, servers of 20 or more tools one line. A subagent started in that turn gets the same hidden set, and a held server only when its task names it.

How Jev judges (`scripts/judge.py`):

- **What Jev reads**: model-auto-switch's state. The last two prompts and the end of the last reply come from the session's transcript, so a resumed session still has them; the start of `CLAUDE.md` or `README.md`; sizes of files the prompt names. Secrets are redacted.
- **The prompt itself, one flow for every length**: what the person typed (pasted blocks taken out; without paste marks, the first and last paragraphs), one line saying what the pasted material is (CSV and its columns, code, a document and its headings…), and the lines inside it that may be requests. When there are more than four such lines, one Choice asks Jev which of them the person is asking with.
- **Three steps**: one Choice over everything hidden (each option is the name, the first sentence and the when-to-use sentence) gives a shortlist: every option Jev gives at least 1%, however many that is (no count cap: relevance decides). Each of those gets its own yes/no question; a Choice splits its probability when several are needed, so this step is what finds the second one. When two or more skills pass, one more Choice asks which fits best, or whether they do different parts of the work: the winner (and any at half its probability or more) keeps its description and the others drop to one line, unless they do different parts. The comparison is skipped when it fails or 2.5 s have already passed.

## Commands

```bash
touch ~/.claude/jev-tools-filter/off     # off from the next session on
mv ~/.claude/jev-tools-filter/off /tmp/  # on again
tail -5 ~/.claude/jev-tools-filter/log.jsonl   # names, scores used, tokens, ms; failures as {"error"}; never the conversation
```

## Tuning

After a change, raise `version` in `.claude-plugin/plugin.json`, run `claude plugin marketplace update jev-plugins` and `claude plugin update jev-tools-filter@jev-plugins`, then `/reload-plugins` or a new session.

Testing a Jev failure without touching the key: `JEV_TOOLS_FILTER_TEST=down` (fails at once), `slow` (outlasts the hook's 4 s) or a file path (down while that file exists) in the environment of a test `claude -p`; nothing is sent to Jev.

Thresholds are at the top of `hooks/register.ts`; the question Jev answers is in `scripts/judge.py`. A wrongly hidden skill costs little (Claude still found 7 of 8 by name alone), so prefer a clearer rule to a lower threshold. Measure on turns that were not used to choose the change.
