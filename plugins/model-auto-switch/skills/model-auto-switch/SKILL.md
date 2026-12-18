---
name: model-auto-switch
description: Tune, test or debug model-auto-switch, the hook that asks TypeSafe's Jev to judge each prompt and injects a "jev-<model>-<effort>" line. Use when the user says a verdict was wrong, the hook is silent or erroring, asks how the router picks a model or effort, wants the router changed, or says 自動切換模型. Not needed to act on a jev- line, which says what to do itself.
---

# model-auto-switch

## How it works

1. **Hook** (`scripts/route.py --hook`, every prompt, ~0.5 s, no Claude tokens). Builds the
   state: the full prompt (secrets redacted), the user's last 2 prompts and the tail of the last
   reply (from the transcript), the start of `CLAUDE.md`, and the size of files the prompt names.
   Prompts starting with `/` and automated notifications are skipped.
2. **Jev** answers 12 questions (`scripts/questions.py`): scope, difficulty, deliberation, risk,
   work_volume (Scores), care, model_requested, effort_requested (Choices), security,
   needs_this_session, open_problem, ambiguity (Nouls).
3. **Code** (`decide()` in route.py) picks a model (haiku, sonnet, opus, fable) and an effort
   (low, medium, high) with the rows below. Default and no-verdict answer: **opus / medium**.
   Each Score reads as the lowest level that covers 70% of its probability, so an unsure Jev
   leans stronger, never cheaper.
4. **Where it runs** (`plan()`), against the session's model (the model of the last reply):
   - a stronger model → subagent, unless the work needs this session (`needs_this_session`):
     then it stays here at **high** effort, fable verdicts included;
   - a cheaper model → subagent only if the work doesn't need this session *and* delegating is
     cheaper; otherwise it stays here at the verdict's effort. Cost compares staying
     (work_volume × steps × the session's real context size from the transcript, at the session
     model's prices) with delegating (~37k subagent start-up + brief + relay, at both models'
     prices); prices in `questions.py`;
   - in a session on fable, work kept here runs at most at medium unless the person named both
     Fable and high effort.
5. **Output**, only when the result differs from the session:
   - other model → `jev-<model>-<effort>: delegate … to a subagent` (Agent with model + effort);
   - same model, other effort → `jev-<model>-<effort>: invoke skill jev-effort-<effort>` (skill
     frontmatter `effort` sets the rest of this turn; invoked before any thinking);
   - risk 2 adds "ask before any step that cannot be undone"; an ambiguous request adds "ask
     before working";
   - nothing to inject (the session's own model at medium) → no message. Otherwise the user
     sees only `Jev: <model> / <effort>`.

### Rows in `decide()`

Model:
- a named model wins;
- else care = "best" (the most careful work, the strongest model) → fable;
- else difficulty (0 haiku, 1 sonnet, 2+ opus), then in order: scope 3 → opus, scope 2 →
  ≥ sonnet; risk 2 (cannot be undone) → opus, risk 1 → one up, at most opus; security → opus;
  `open_problem` ≥ 0.7 (the goal or the standard for a good answer is itself unsettled: abstract
  questions, a direction or design with no spec and no named options, "something feels wrong and
  I can't say what") **and** difficulty most likely analytical or expert → fable; care = "quick"
  with risk 0 and no security → at most sonnet. Hard, long or risky work with a recognisable
  finish (a subtle bug, a proof, a trade-off between named options) stays on opus.

Effort: a named effort wins; "best" → high; otherwise the deliberation level, risk 2 → high,
risk 1 → ≥ medium, "quick" with risk 0 → low.

Fable runs at **medium**. A named low or medium effort still wins; fable / high only when the
person names both Fable and high effort ("fable, high effort…"). A named high effort alone,
"best", and care words (嚴格、仔細、徹底、認真、嚴謹) stay at fable / medium. Care words are
`care`, not `effort_requested` (the question says so). Jev usually reads a bare "high effort" or
深入思考 as care = "best" too, so without a named model such a prompt lands on fable / medium;
"opus, high effort" gives opus / high.

## Commands

```bash
S=<this skill's folder>/scripts      # e.g. ~/.claude/plugins/cache/jev-plugins/model-auto-switch/<version>/skills/model-auto-switch/scripts
python3 $S/route.py --explain "prompt"     # verdict, reasons, answers, tokens, ms
python3 $S/route.py --json "prompt"        # plus the exact state sent
python3 $S/route.py off | on | status      # kill switch
tail -5 ~/.claude/model-auto-switch/log.jsonl
```

`--explain` shows the verdict from `decide()`; where the work ran (`plan()`) is in the hook's log
entry (`mode`, `why`).

## Tuning

1. Reproduce with `--explain`. Done when you can say whether a Jev answer or a row was wrong.
2. Fix structurally (a clearer level description, a new question, a row with a reason), with
   wording that describes a class of request rather than the test prompts.
3. Measure: run `--explain` on the reproduced prompt and on a few prompts of your own that were
   not used to choose the change, before and after. Done when the reproduced prompt gets the
   expected verdict and the other prompts keep their verdicts.

## Troubleshooting

The hook comes with the plugin (`hooks/hooks.json`, UserPromptSubmit); it sets
`JEV_SKILL_PREFIX` so the line names the plugin's skills (`model-auto-switch:jev-effort-high`).
A failed call shows `Jev: 無判斷…` and keeps the session as is. No message at all is normal when
the verdict is the session's model at medium.

When the hook seems silent or wrong, check in order:
1. The last line of `~/.claude/model-auto-switch/log.jsonl`: an `error` field names the failure.
   No entry for the prompt means the hook skipped it or did not run.
2. `route.py status`: `off` means the kill switch (or `MODEL_AUTO_SWITCH=off`).
3. The key: `TYPESAFE_API_KEY` or `~/.config/typesafe/api_key`.

Done when a fresh test prompt adds a log entry with a `route` field and no `error`. Docs:
https://docs.typesafe.ai/llms.txt.
