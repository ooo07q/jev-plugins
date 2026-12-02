# claude-tools

[中文](README.md)

A few plugins that make Claude Code cheaper and more accurate, and an Obsidian template where AI organises your notes.

| Name | What it does | Needs |
|---|---|---|
| **model-auto-switch** | Before each prompt, Jev judges how hard it is; Claude then switches model (through a subagent) or effort | Jev key |
| **jev-tools-filter** | Jev judges which skills and tools a prompt needs; the rest are folded away, so the context is smaller | Jev key; best with model-auto-switch |
| **llm-wiki** (a template, not a plugin) | AI turns your notes into a linked wiki: ingest, query, lint | Obsidian, Jev key |

Jev is [TypeSafe](https://typesafe.ai)'s judgment model. Put the key in `TYPESAFE_API_KEY` or in `~/.config/typesafe/api_key`.

## Install the plugins

In Claude Code:

```
/plugin marketplace add ooo07q/claude-tools
/plugin install model-auto-switch@claude-tools
/plugin install jev-tools-filter@claude-tools
```

Install only what you need. They take effect in the next new session.

## model-auto-switch

On each prompt Jev answers 11 fixed questions (scope, difficulty, risk, how much thought…) and code picks a model and an effort:

- Another model: Claude hands the work to a subagent on that model.
- Only another effort: Claude first invokes the matching skill (`jev-effort-low` / `jev-effort-high`), then works.
- The default (opus / medium) shows nothing.

Turn it off: `python3 <skill folder>/scripts/route.py off`. Details in [SKILL.md](plugins/model-auto-switch/skills/model-auto-switch/SKILL.md).

## jev-tools-filter

Claude Code puts every skill's and tool's description into the context of every session. This plugin asks Jev first: what the prompt needs stays, the rest keeps only its name (and can still be called).

Measured on the author's setup (60 skills; yours will differ):

- Context per call: about 16,000 tokens instead of about 35,000.
- A 4-prompt conversation: 0.13–0.15 USD instead of 0.26.
- 27 test prompts needing 0–4 skills: 45 of the 46 needed skills found.
- Jev: about 5,000 tokens a prompt.

Turn it off: `touch ~/.claude/jev-tools-filter/off`.

## llm-wiki template

A ready-to-use version of Andrej Karpathy's [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) idea. His note describes the pattern; this adds:

- `/ingest`, `/query`, `/lint`, `/status`, and a `CLAUDE.md` with the steps written out
- `tools/wiki.py`: search, lint, the index, PDF to notes, citing sources
- `tools/jev.py`: Jev judges what to ingest first, which pages a note mentions, which claims conflict, which links are missing
- page templates for people, concepts, sources and analyses
- search that matches Traditional and Simplified Chinese

To use it:

1. Copy the `llm-wiki/` folder as a new vault and open it in Obsidian.
2. Put material (web clips, transcripts, PDFs) in `raw/`.
3. Start Claude Code in that folder; `/status` shows the state, `/ingest` starts.

The journal (`raw/journal/` or Obsidian's daily-notes folder) and folders that read like one are never sent to Jev. Close any other folder in `tools/private.json`, e.g. `{"raw/letters": true}`.

Converting PDFs needs [uv](https://docs.astral.sh/uv/).

For a version with an interface, see [Lumen](https://github.com/ooo07q/lumen).

## License

MIT, see [LICENSE](LICENSE).
