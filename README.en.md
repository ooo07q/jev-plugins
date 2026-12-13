# claude-tools

[中文](README.md)

Two Claude Code plugins: one picks the model for each prompt by how hard it is, the other folds away the skills and tools a prompt does not need. Both ask Jev. Plus three subagents you copy into `~/.claude`.

| Plugin | What it does | Needs |
|---|---|---|
| **model-auto-switch** | Before each prompt, Jev judges how hard it is; Claude then switches model (through a subagent) or effort | Jev key |
| **jev-tools-filter** | Jev judges which skills and tools a prompt needs; the rest keep only their names, so the context is smaller | Jev key; best with model-auto-switch |

Jev is [TypeSafe](https://typesafe.ai)'s judgment model. Put the key in `TYPESAFE_API_KEY` or in `~/.config/typesafe/api_key`.

## Install

In Claude Code:

```
/plugin marketplace add ooo07q/claude-tools
/plugin install model-auto-switch@claude-tools
/plugin install jev-tools-filter@claude-tools
```

Install only what you need; it takes effect in the next new session. Already installed? Run `/plugin marketplace update claude-tools` first, then update the plugins.

## model-auto-switch

On each prompt Jev answers 12 fixed questions (scope, difficulty, risk, how much thought, whether the work needs this conversation…) and code picks a model and an effort:

- haiku, sonnet and opus, each at low, medium or high.
- Open problems with no settled answer (which direction to take, a design that feels wrong for reasons you can't name) go to fable at medium. Fable runs at high only when the prompt names both fable and high effort.
- A model or effort you name ("just use haiku", "opus high effort") wins.

Then:

- Another model: Claude hands the work to a subagent on that model. If the work needs this conversation it stays: a stronger verdict runs here at high effort, a cheaper one is handed off only when that is actually cheaper.
- Only another effort: Claude first invokes `jev-effort-low` or `jev-effort-high`, then works.
- The session's own model at medium: nothing is shown.

Turn it off: `python3 <skill folder>/scripts/route.py off`. Rules and tuning in [SKILL.md](plugins/model-auto-switch/skills/model-auto-switch/SKILL.md).

## jev-tools-filter

Claude Code puts every skill's and tool's description into the context of every session. This plugin asks Jev first which ones the prompt needs:

- Likely used: the full description, as usual.
- Maybe used: one line (what it is, when to use it).
- Not used: the name only. It can still be called by name.
- A tool server with 20 or more tools is reduced to one line when not needed, and ToolSearch still finds it.

On each later prompt Jev judges only what is hidden and adds back what that prompt needs. Nothing already sent is changed, so the prompt cache stays valid. If Jev fails on a prompt, that prompt changes nothing and the next one is judged as usual.

Measured on the author's setup (about 60 skills; yours will differ):

- Context per call: about 16,000 tokens instead of about 35,000.
- A 4-prompt conversation: 0.13–0.15 USD instead of 0.26.
- 31 test prompts: all 17 needed skills found.
- Jev: about 9,000 tokens and about 1 s a prompt.

Turn it off: `touch ~/.claude/jev-tools-filter/off` (from the next session on). Details in [SKILL.md](plugins/jev-tools-filter/skills/jev-tools-filter/SKILL.md).

## experts (not a plugin: copy them in)

Three subagents, and a hook that keeps two of them from changing files:

| Subagent | What it does | Model |
|---|---|---|
| **researcher** | Searches the web, docs and source to answer one question, with sources. Read-only | sonnet |
| **reviewer** | Reviews a change for correctness, risk and gaps; may run tests and type checks. Read-only | sonnet |
| **writer** | Writes or rewrites the text files it is given; never touches code | haiku |

`hooks/read_only_bash.py` lets through only read and search commands (plus common test and type-check runners for reviewer), and runs what it lets through inside macOS `sandbox-exec`, which cannot write outside the temp folders. macOS only.

Subagents shipped in a plugin cannot carry hooks ([docs](https://code.claude.com/docs/en/sub-agents)), so these are copied in by hand:

```
cp experts/agents/*.md ~/.claude/agents/
mkdir -p ~/.claude/hooks && cp experts/hooks/read_only_bash.py ~/.claude/hooks/
```

In a new session the main agent can call them with `Agent`.

## License

MIT, see [LICENSE](LICENSE).
