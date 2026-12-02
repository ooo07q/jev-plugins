---
name: jev-tools-filter
description: Turn on, turn off, check or tune jev-tools-filter, the mod that lets TypeSafe's Jev pick which skills and tool servers each request needs and keeps the rest out of the context. Use when the user says a skill or tool was not found or was wrongly hidden, asks why the context is small or what is hidden, wants jev-tools-filter on, off, tested or changed, or mentions 工具篩選、關閉沒用到的工具、節省 context. Not needed to use a hidden tool: every hidden skill is still callable by name.
---

# jev-tools-filter

## What it does

Per session, with no shared settings changed:

1. Six large built-in tools (Artifact, Workflow, ScheduleWakeup, ReportFindings, SendFeedback, ListAgents) load through ToolSearch instead of up front.
2. Before the first reply Jev judges every skill against the request. Those at 0.2 or more keep their description; the rest keep only their name, and can still be called.
3. A tool server with 20 or more tools is reduced to one searchable line unless Jev scores it 0.2 or more.
4. On each later prompt Jev judges only what is hidden and adds what that prompt needs. What was already sent is never changed, so the prompt cache stays valid.
5. A capability the prompt names is always shown. If Jev cannot be reached, nothing is hidden.

How Jev judges (`scripts/judge.py`):

- **What Jev reads**: model-auto-switch's state. The last two prompts and the end of the last reply come from the session's transcript, so a resumed session still has them; the start of `CLAUDE.md` or `README.md`; sizes of files the prompt names. Secrets are redacted.
- **The prompt itself, one flow for every length**: what the person typed (pasted blocks taken out; without paste marks, the first and last paragraphs), one line saying what the pasted material is (CSV and its columns, code, a document and its headings…), and the lines inside it that may be requests. When there are more than four such lines, one Choice asks Jev which of them the person is asking with.
- **Two steps**: one Choice over everything hidden (each option is the name and the first sentence) gives a shortlist of five; each of those five then gets its own yes/no question. A Choice splits its probability when two are needed, so the second step is what finds the second one.

## Commands

```bash
touch ~/.claude/jev-tools-filter/off     # off from the next session on
mv ~/.claude/jev-tools-filter/off /tmp/  # on again
tail -5 ~/.claude/jev-tools-filter/log.jsonl   # names, scores used, tokens, ms; never the conversation
```

## Tuning

Thresholds are at the top of `hooks/register.ts`; the question Jev answers is in `scripts/judge.py`. A wrongly hidden skill costs little (Claude still found 7 of 8 by name alone), so prefer a clearer rule to a lower threshold. Measure on turns that were not used to choose the change.
