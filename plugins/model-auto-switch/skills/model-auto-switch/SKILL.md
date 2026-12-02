---
name: model-auto-switch
description: >
  Tune, test or debug the Jev model router (model-auto-switch): a UserPromptSubmit hook asks
  TypeSafe's Jev to judge each prompt and injects a "jev-<model>-<effort>" line. Use when the
  user says a verdict was wrong, the hook is silent or erroring, asks how the router works or
  wants it changed, or mentions Jev, TypeSafe, route.py, questions.py, 自動切換模型. Not needed
  to act on a jev- line: the line itself says what to do.
---

# model-auto-switch

## How it works

1. **Hook** (`scripts/route.py --hook`, every prompt, ~0.5 s, no Claude tokens). Builds the
   state: the full prompt (secrets redacted), the user's last 2 prompts and the tail of the last
   reply (from the transcript), the start of `CLAUDE.md`, and the size of files the prompt names.
2. **Jev** answers 11 questions (`scripts/questions.py`): scope, difficulty, deliberation, risk
   (Scores), work_volume (Score), care, model_requested, effort_requested (Choices), security,
   needs_this_session, ambiguity (Nouls).
3. **Code** (`decide()` in route.py) picks one of 9: haiku / sonnet / opus × low / medium / high.
   Default and no-verdict answer: **opus / medium**. Each Score reads as the lowest level that
   covers 70% of its probability, so an unsure Jev leans stronger, never cheaper.
4. **Where it runs** (`plan()`): a stronger model → subagent; a cheaper model → subagent only if
   the work doesn't need this session (`needs_this_session`) *and* it is cheaper. Cost compares
   staying (work_volume × steps × the session's real context size from the transcript, opus
   prices) with delegating (~37k subagent start-up + brief + relay); prices in `questions.py`.
   Staying keeps Jev's effort.
5. **Output**, only when the result differs from the session:
   - other model → `jev-<model>-<effort>: delegate … to a subagent` (Agent with model + effort);
   - same model, other effort → `jev-<model>-<effort>: invoke skill jev-effort-<effort>` (skill
     frontmatter `effort` sets the rest of this turn; invoked before any thinking);
   - opus / medium → nothing injected and no message. Otherwise the user sees only `Jev: <model> / <effort>`.

Rows in `decide()`: a named model or effort wins; "best" → opus, high; otherwise model =
difficulty (0 haiku, 1 sonnet, 2+ opus), scope 3 → opus, scope 2 → ≥ sonnet, risk 1 → one up,
risk 2 (cannot be undone) → opus, high effort, and "ask before that step"; security → opus; "quick" → ≤ sonnet,
low, unless risky. Effort = deliberation level, risk 1 → ≥ medium.

## Commands

```bash
S=<this skill's folder>/scripts      # e.g. ~/.claude/plugins/cache/claude-tools/model-auto-switch/<version>/skills/model-auto-switch/scripts
python3 $S/route.py --explain "prompt"     # verdict, reasons, answers, tokens, ms
python3 $S/route.py --json "prompt"        # plus the exact state sent
python3 $S/route.py off | on | status      # kill switch
tail -5 ~/.claude/model-auto-switch/log.jsonl
```

## Tuning

Reproduce with `--explain`; decide whether Jev's judgment or a row was wrong. Fix structurally
(a clearer level description, a new question, a row with a reason), never with wording that names
test cases. Measure on a few prompts of your own before and after, including some that were not
used to choose the change.

## Troubleshooting

The hook comes with the plugin (`hooks/hooks.json`, UserPromptSubmit); it sets `JEV_SKILL_PREFIX` so the line names the plugin's skills (`model-auto-switch:jev-effort-high`). Key:
`TYPESAFE_API_KEY` or `~/.config/typesafe/api_key`. A failed call shows `Jev: 無判斷…` and keeps
the session as is. Docs: https://docs.typesafe.ai/llms.txt.
