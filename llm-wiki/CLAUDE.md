# Wiki Schema

This vault is an **LLM-maintained personal wiki**. You (the LLM agent) are the wiki's
maintainer: you read raw sources, compile what they say into interlinked wiki pages,
and keep everything consistent as new material arrives. The human curates sources,
asks questions, and steers emphasis. The human reads the wiki in Obsidian; you write it.

Read this file at the start of every session, then the last few entries of `wiki/log.md`
(`python3 tools/wiki.py log`). Don't read `wiki/index.md` (~60k tokens): it is the human's catalogue
in Obsidian. To find pages, use `python3 tools/jev.py query` (§5).

---

## 1. Layout

```
CLAUDE.md            ← this schema (co-evolved with the human; propose edits, don't silently change)
README.md            ← short how-to for the human
raw/                 ← SOURCES. Read-only (exceptions below)
  *.md               ← sources live at the top level (web clips, transcripts, notes)
  <book title>/      ← a converted book, one note per chapter
  essays/            ← the human's own finished articles (a vault may call it 作品/; the tools take either)
  journal/           ← daily notes the human writes (Obsidian Daily Notes go here; never sent to an AI)
  assets/            ← images (Obsidian's attachment folder) and original PDF files (converted to raw notes automatically)
  (anything else)    ← the human may organise raw/ however they like
wiki/                ← THE WIKI. You own this layer entirely.
  index.md           ← catalog of every wiki page (generated, §4)
  log.md             ← append-only chronological record of operations (§4)
  Overview.md        ← the big picture: current synthesis across everything
  sources/           ← one summary page per ingested source
  entities/          ← people, organisations, places, products, works, projects
  concepts/          ← ideas, themes, topics, habits, frameworks, recurring questions
  analyses/          ← filed answers to queries: comparisons, deep-dives, timelines
  dashboard.base     ← Obsidian Bases table over all wiki pages (don't edit by hand)
templates/           ← page templates (Templater / core Templates); copy their shape
tools/wiki.py, jev.py ← helper CLI and Jev judgments (§5)
tools/pdf2raw.py     ← PDF → raw note converter (run by `wiki.py status`)
tools/chapters/      ← hand-written chapter lists for books whose PDF has no outline
tools/*.json         ← the tools' caches and tables, never edited by hand (§5); tools/private.json is the human's own (§6)
.claude/commands/    ← slash commands: /ingest /query /lint /status (they point to §3)
```

**raw/ is read-only**: never edit, move or delete a raw file. If a source looks wrong, say so in
the wiki and to the human. The only exceptions:
- A skill the human runs may add new source files (never change existing ones).
- The `source:` list of an essay in `raw/essays/` (Ingest step 5); the rest of the essay stays untouched.
- Web images may be downloaded and their links replaced with `![[name]]` (Ingest step 2). When a
  deleted local image is no longer wanted, put its original URL back.
- `tools/pdf2raw.py` adds a note for each new PDF (it never overwrites).

Raw files stay where they are after ingest: a raw file is "processed" when a source page's
`source_path` points to it (or to its book folder). `wiki.py status` lists the rest.

### PDF notes
`wiki.py status` converts new PDFs anywhere under `raw/assets/`. A converted note has clip frontmatter
(metadata from the PDF's DOI or arXiv id), `pdf:` (the only link back to the PDF, which is renamed to
match the note), `<!-- p.N -->` page markers (cite page numbers with them), figures in
the attachment folder under `<title>/`, and its references. **Never read the PDF itself when its note exists**
(~3× the tokens).
- Books become `raw/<title>/`, one note per chapter, from the PDF's outline. A book without one
  stays a single note unless it has a chapter list `tools/chapters/<pdf name>.txt`: one
  `Chapter title | PDF page` per line, plus optional `title:`, `author:`, `published:` lines.
  To split a single-note book: write the list from its printed contents, checked against the
  headings in the text; move the old note to the Trash; re-run the converter on the PDF; for an
  ingested book, also update its source page's `source_path`.
- Scanned PDFs are OCR'd with macOS's Apple Vision (`ocr:` in the frontmatter). Scanned books have
  typos: fix obvious ones silently in the wiki, and check the PDF page before quoting verbatim.
  Scans that still can't be converted keep their name.

---

## 2. Page conventions

### File names and links
- File name = page title, human-readable, e.g. `wiki/concepts/Sleep Debt.md`,
  `wiki/entities/Andrej Karpathy.md`. Titles must be **unique across the whole wiki**
  (Obsidian resolves `[[links]]` by name). Avoid `/ \ : * ? " < > | # ^ [ ]` in titles.
- Source pages: title of the source, e.g. `wiki/sources/The Case for Slow Productivity.md`.
  Suffixes, only when needed to keep titles unique or clear:
  - ` (essay)` for the human's own articles in `raw/essays/`, e.g. `Plato — From Philosopher-King to Rule of Law (essay)`
  - ` (Wikipedia)` for Wikipedia clips, e.g. `E. H. Carr (Wikipedia)`
  - ` (Author)` or ` (Author Year)` to tell sources with the same title apart, e.g. `(Carr)`, `(Coase 1937)`
  - ` (source)` when the title would collide with an entity/concept title
- Link with Obsidian wikilinks: `[[Page Title]]` or `[[Page Title|display text]]`.
  Never use markdown `[text](path.md)` links between wiki pages.
- Link to raw files with a path wikilink: `[[raw/assets/pdf/some-file.pdf]]`.
- Link generously: the first mention of any entity/concept on a page should be a link,
  even if the target page doesn't exist yet (that marks a page worth creating;
  lint reports these as "wanted pages").

### Language
Write wiki pages in English, whatever the source's language. Keep key terms and short
quotes in the original next to the English (對明義理, "Righteousness toward the Ming"),
since translation loses wording. Keep proper nouns in their original form; names in other
languages go in `aliases` (next section). Talk with the human in their language.

### Aliases
Aliases are a page's other names. Obsidian resolves `[[links]]` with them, `search` weights
them, and `outline --hits` uses them to spot the page in sources. So:
- **Another name for the same thing, nothing broader.** Test: wherever the word appears, does
  it almost always mean this page's subject, even in passing? 皇太極, 工作記憶, "Hume" for
  David Hume pass, and so does a subtopic that lies wholly inside the subject (jailbreak on LLM
  Security, bourbon on Whisky); touch, judgment, 失败, 設計 don't, nor do a neighbouring idea or an
  opposing view (predictive coding on the Free Energy Principle, relationalism on substantivalism). When unsure, look at how
  raw/ mostly uses the word (觸覺 stays on Robot Tactile Sensing because the sources using it are
  mostly robotics).
- **One page per name.** An alias never equals another page's title or another page's alias
  (a source page doesn't take its subject's name: the essay on Plato doesn't alias 柏拉圖).
- **Every concept has a Traditional Chinese name**, the one the human would type (`wiki.py lint` checks
  it while this rule is here: delete the rule to turn the check off). Taiwan
  usage first; add the mainland wording only when it differs (創辦人模式 / 創始人模式,
  矽谷 / 硅谷). If a concept has no Chinese name in use, tag it `no-zh-name`.
- **People, companies and other proper nouns: no translations.** Add a Chinese name only
  when it is the subject's own (黃仁勳, 馬雲, 安克創新, 輝達), or when sources in raw/ write
  it that way (柏拉圖 in the human's essays, 马斯克 in Simplified sources) — never one you
  made up (彼得·提爾 appeared in no source and was removed), and never an everyday word (蘋果).
- **`not_aliases`: phrases that contain a page's name but mean something else**, e.g. Sales
  `not_aliases: ["sales tax"]`, Intelligence `["artificial intelligence"]`. Matching skips
  them (the longer phrase wins), so they stop false hits without dropping the name. Add a
  phrase only if it means something else ("marketing costs" is Coase's transaction cost);
  leave it if it is the same thing ("Scotch whisky").
- Don't add Simplified copies: the tools fold Simplified to match (§5). Existing Simplified
  aliases stay (links may use them; Simplified sources match them).

### Frontmatter (required on every wiki page except index.md and log.md)

```yaml
---
type: source | entity | concept | analysis | overview
title: Page Title
aliases: []
tags: []
created: YYYY-MM-DD
updated: YYYY-MM-DD
sources: []          # wikilinks to source pages that inform this page, e.g. ["[[Some Article]]"]
summary: "One line, used in index.md and the dashboard."
---
```

Extra fields by type:
- **source**: `source_path` (path under raw/, e.g. `raw/foo.md`), `source_type`
  (article | paper | book | chapter | podcast | video | journal | note | data | other),
  `author`, `published` (date if known), `url` (if known), `ingested` (date).
- **entity**: `kind` (person | org | place | product | work | project | other).
- **entity / concept** (optional): `not_aliases` (§2 Aliases).
- **analysis**: `question` (the question it answers).

Keep frontmatter valid YAML: always double-quote `summary:` and any value containing `: ` or `#`;
quote wikilinks inside YAML (`"[[X]]"`). `lint` flags unquoted values that would break YAML.

### Body structure
Follow the templates in `templates/`. In short:
- **source**: TL;DR → Key points → Notable details/quotes → Connections (what pages it
  touched and how) → Open questions.
- **entity / concept**: one-paragraph summary at top → sections that grow over time →
  `## Timeline` (if dated facts) → `## Tensions & open questions` → `## Sources`.
- **analysis**: the question → the answer → reasoning/evidence → caveats → sources.

### Citations
Every substantive claim on entity/concept/analysis/overview pages must cite where it came
from, inline, as a link to the source page: `... sleeps 6h on average ([[Why We Sleep]]).`
Your own inferences are allowed but must be marked: `*(inference)*`.

### Contradictions, uncertainty, staleness
- When a new source conflicts with an existing claim, **don't overwrite silently**. Keep
  both, cite both, and add a callout:
  ```
  > [!warning] Contradiction
  > [[Source A]] says X; [[Source B]] (newer) says Y. Likely reason: …
  ```
- Superseded claims: strike or move to a "Previously" note with the date, cite the newer source.
- Open questions: `> [!question]` callouts. These feed lint and suggestions for new sources.

### Sizing
- Prefer a new page over a bloated section once a topic has ~3+ substantive facts or is
  referenced from 2+ pages.
- Pages should stay readable; if a page passes ~800 lines, split it and link the parts.

---

## 3. Workflows

**Jev in the workflows.** `tools/jev.py` asks Jev (TypeSafe) fixed questions about one item at a
time and prints decisions. A clear answer (probability ≥ 0.8 or ≤ 0.2) decides; "check" (between)
means read the text and decide yourself.
Jev's lists are a filter, not a verdict: you still judge what you write. If a Jev call fails, go on
without it and say so in the report (except in Query: there, stop and tell the human).

### Ingest (`/ingest [path]`)
Default: one source at a time, with the human in the loop. In batch mode ("batch", "all"),
skip step 3 and give one combined report at the end.
1. **Pick.** The argument, or the top of `python3 tools/jev.py triage` (it converts new PDFs
   first, and judges only units it hasn't seen). Its decisions:
   `ingest` and `continue a work` (the rest of a work already begun) in priority order (a note
   one of the human's essays draws on gets +3 and is marked `← essay 〈…〉`);
   `check` (read the opening and decide); `duplicate?` (ask the human; keep the most complete
   version); `reconvert` and `skip (no content)` (report, don't ingest).
   If the argument is a PDF, ingest its converted note. If it is one of the human's essays and prep
   (step 2) lists sources of it not yet ingested, ingest those first, then the essay: otherwise its
   pages can cite only the essay and need redoing once the sources come in.
2. **Read**, at most ~35k tokens in one go, by the reading mode prep's map gives:
   - "read it whole" (up to ~35k): read the note whole, Chinese or English.
   - LONG (the skim fits in ~35k): skim the whole note, then read in full the abstract/introduction,
     conclusion, and the parts the skim and hits mark.
   - VERY LONG: pick sections from the headings and hits, skim those up to ~35k, then read the key
     parts in full.
   - "整篇讀" / read it whole: read everything, whatever the length.
   - A book: one chapter note at a time, each by the same rule.
   **Run `python3 tools/jev.py prep <file>` once, before reading** (not `outline` as well: its map
   is prep's first section). One report, in sections:
   - map: size, reading mode, sections with line numbers (use them with Read offset/limit).
   - web images (web clips only): see **Web images** below.
   - pages the note mentions: which matches really mean the page (weight 2 = a main subject of
     the note: integrate there) and which are false matches (fix the alias or add `not_aliases`).
     These are also the existing pages to update; for the source's main subjects that no name
     matched, `jev.py query "<subject>"` finds the rest (don't read `wiki/index.md`).
   - new terms: create a page now / worth a page if other sources mention it / same as an existing
     page / conversion artefact (fix silently).
   - not_aliases phrases: those marked "add to not_aliases" go into that page's `not_aliases`.
   - skim (LONG notes): the most central paragraphs, one sentence each (~15% of each part). For a
     VERY LONG note, pick sections from the map and run `jev.py skim <file> --lines A-B`.
   A section that fails says FAILED; for the skim, fall back to `wiki.py outline <file> --skim`
   (word statistics, weaker). Say in the report what failed. `outline <file> --hits` (per part,
   the pages mentioned and new terms) helps when you need to know where in the note a page comes up.
   Note in the source page which parts were read (`> [!note] Read in parts: …`).
   **Web images**: prep's images section ends with a `wiki.py images <file> --apply --skip …`
   line; run it before reading. Download images that carry content
   (figures and tables, images the text discusses, maps, charts, diagrams, document scans,
   archaeological photos); keep the URL of avatars, logos, ads and promos, author photos, banners,
   tiny or repeated images, name-only galleries, YouTube embeds and inline SVG icons. When unsure,
   download: a dead URL can't be recovered. If a download fails, tell the human. Read the text
   first, then view important images separately.
3. Tell the human the 3–7 key takeaways in a few lines, and what you plan to touch.
4. Write `wiki/sources/<Title>.md` from `templates/source.md`. Then run
   `python3 tools/jev.py check-source "<Title>"`: it lists raw parts whose main point the page
   leaves out and bullets the raw note doesn't back (names, numbers, attributions). Read those
   passages; add what's missing, fix what's wrong. It is a filter: it misses about a third of
   omissions and some changed numbers, and sometimes calls a partial omission a main one.
   For an essay, it ends by listing the essay's sources not yet ingested: say so in the report
   (they are the natural next ingest).
5. **Integrate**: for each important entity/concept, update its page (create if needed).
   Add facts with citations, update summaries, add timeline entries, flag contradictions,
   add cross-links in both directions where natural. Typical ingest touches 5–15 pages.
   New pages follow §2 Aliases. To add to existing pages, write the new text as blocks headed
   `=== Page Title | Section` in one file (scratchpad) and run
   `python3 tools/wiki.py cite FILE --source "<Title>"` (`--dry-run` first if unsure): each block goes
   at the end of that section, or as a new `## Section` before Timeline / Tensions / Related /
   Sources, and the page gets the source in `sources:` and `## Sources` and today's `updated:`.
   Edit by hand only what isn't an addition (a fix, a summary change, a contradiction callout).
   **Essays**: the last section of `check-source` (step 4; also `jev.py essays "<title>"`). For "add"
   (the essay draws on the source; confirm the part) and for "check" where you find the essay's
   sentence the source backs, run `python3 tools/wiki.py essay-source "<essay>" --source "<Title>"`:
   it adds the raw note to the essay's `source:` list and the source to the essay's wiki page. For a
   book, pass `--raw` for each chapter the essay uses (the book's own note if it uses most of them).
   A URL in that list may be replaced by the raw note that has it (by hand).
6. Update `wiki/Overview.md` if the big picture shifted.
7. Append to `wiki/log.md` (§4). The `updated:` list is the one `wiki.py cite` printed.
8. Run `python3 tools/wiki.py lint` (it rebuilds index.md first); fix errors you introduced and the
   name warnings in its first block, about pages created or changed today (concept without a
   Traditional Chinese name, shared alias). Wanted pages are fine.
9. Report back: pages created/updated, contradictions found, suggested follow-ups.

### Query (`/query <question>`)
1. Run `python3 tools/jev.py query "<question>"` with the human's question as asked. It lists the top
   20 pages (Jev's probability that the page helps, path, summary) and, when the question has rare
   keywords (a name, a number, an uncommon Chinese term), BM25 pages that contain them, marked
   `[bm25]` (a card can't show what only the page body says). Don't read `wiki/index.md` (~60k tokens).
   **If it fails, stop**: tell the human the error and ask how to go on (retry, wait, or
   `wiki.py search`); don't fall back to `wiki.py search` on your own.
2. From the summaries, pick the pages to read and read them (follow links; go to raw sources only if
   the wiki is thin). Skip `[bm25]` pages whose summary shows the keyword is incidental. If the list
   looks short for a broad question, rerun with `-n 40`.
3. Answer with citations to wiki pages (`[[Page]]`). Say clearly where the wiki lacks
   information, and suggest what source would fill the gap.
4. If the answer is substantial (comparison, analysis, timeline, new connection), offer
   to file it as `wiki/analyses/<Title>.md` — or just do it if the human said so. Filed
   analyses get indexed and logged like any other page, and relevant entity/concept pages
   link back to them.
Output forms besides markdown are fine when asked: tables, Mermaid diagrams, Marp slides
(`marp: true` frontmatter), matplotlib charts saved to `wiki/analyses/assets/`, Obsidian canvases.

### Lint (`/lint`)
1. Run `python3 tools/jev.py lint` (`--all` for everything unresolved): one report, starting with
   `wiki.py lint` and `stats`. Fix the mechanical errors.
2. Semantic pass, reading pages: contradictions between pages, stale claims a newer source
   superseded, concepts mentioned often but lacking a page (wanted pages linked 2+ times),
   missing cross-references, thin pages, orphans, gaps a web search could fill.
   Use the report's Jev sections first (by default they list only what is new since the last run):
   Contradictions (the `contradictions` section, also `jev.py contradictions`): it compares every two source pages that link the
   same entity/concept page (whole source pages, not raw notes: tested better) and lists the pairs
   new or changed since the last run that Jev says conflict, then the unsure ones. Read both pages;
   a factual conflict gets a `[!warning] Contradiction` callout on the topic page; opposing schools
   go in a short "Positions" section there that sets the views side by side, not one callout each.
   Cross-references (the `missing links` section, also `jev.py links --apply`): it links the first unlinked mention of a
   page wherever Jev is sure it means that page, and lists the unsure ones new since the last run:
   link those by hand when they name the page.
3. Names (the `aliases` section, also `jev.py aliases`): it lists aliases that name something else or more than the page
   (remove them, or move a phrase to `not_aliases`) and entity Chinese names found in no raw
   note (keep only the subject's own name); judge each against §2 Aliases. The `not_aliases phrases` section
   (also `jev.py phrases`) lists phrases across raw/ that contain a page's name but mean something
   else: "add to not_aliases" ones go into that page's `not_aliases` (§2), unsure ones you judge.
4. Fix what's clearly fixable; list the rest for the human with suggested questions and
   sources to look for. Log it.

---

## 4. index.md and log.md formats

**index.md** is generated from every page's `summary:`, by type, one line per page: `wiki.py lint`
rebuilds it whenever a page was added, renamed or re-summarised (`wiki.py index` does it by hand).
Never edit it by hand (fix the page's `summary:` instead). It is for the human; don't read it.

**log.md** — append-only, newest at the bottom. Each entry starts with a parseable header:
```
## [YYYY-MM-DD] ingest | Source Title
- created: [[A]], [[B]]
- updated: [[C]], [[D]]
- notes: contradiction with [[E]] about X; asked human to …
```
Operation names: `ingest`, `query`, `lint`, `refactor`, `schema`, `setup`.

---

## 5. Tools

What to do with each command's output is in §3; this is the list. Run from the vault root.

`python3 tools/wiki.py <command>` (stdlib only):
- `status [-n 10] [--no-convert]` — converts new PDFs (`uv` + `tools/pdf2raw.py`); page counts; what
  waits in raw/ by unit (a note or a folder), the top N in triage's order; failed PDFs; recent log
- `lint` — rebuilds index.md, then the mechanical check (exit 1 on errors), §2 name rules included;
  warnings about pages created or updated today first, unprocessed raw as one count line
- `cite FILE --source TITLE [--dry-run]` — Ingest step 5: add blocks to existing pages
- `essay-source ESSAY --source TITLE [--raw raw/…] [--dry-run]` — Ingest step 5: the essay draws on
  the source (its `source:` list and its wiki page's `sources:`)
- `outline FILE [--hits] [--skim] [--lines A-B]` — the map prep shows; `--hits` pages and new terms
  per part; `--skim` the word-statistics skim (fallback for `jev.py skim`)
- `images FILE [--apply] [--skip N,M] [--take N]` — web images → the attachment folder, under `<title>/`
- `phrases [FILE]` — page names mostly used inside one phrase: `not_aliases` candidates
- `search "query" [-n 10]` — BM25 over wiki pages, for exact names; it matches words, so a Chinese
  question about English pages finds little
- `log [-n 5]`, `stats [-n 15]`, `index` (by hand; lint and `jev.py query` rebuild what they need)
- Chinese folding: `search`, `outline --hits`, `lint` and jev.py fold Traditional to Simplified
  (`tools/t2s_chars.json`), so 工作記憶 matches 工作记忆. Obsidian's search doesn't.

`python3 tools/jev.py <command>` (stdlib; key in `TYPESAFE_API_KEY` or `~/.config/typesafe/api_key`;
~$0.04 per million input tokens, so cost is no reason to skip it). Each command ends by saying how
many items got no answer from Jev: say so in the report. Unchanged answers are cached in
`tools/*.json` (`triage`, `links`, `contradictions`, `aliases` + `aliases_use`, `phrases`), so a rerun
asks only about what is new or changed; `--all` lists everything unresolved, `--redo` asks again.
The journal (`raw/journal/`, or Obsidian's daily-notes folder), folders that read like one, folders closed in
`tools/private.json`, and pages drawn from them are never sent.
- `triage [--limit N] [--redo] [--no-convert]` — Ingest step 1
- `prep FILE` — Ingest step 2 (map, images, hits, terms, phrases, skim); each part also runs alone,
  e.g. `skim FILE --lines A-B`
- `check-source TITLE` — Ingest steps 4–5 (omissions, unbacked bullets, then `essays`)
- `query "QUESTION" [-n 20] [--bm25 5]` — Query step 1 (rare keywords per `tools/zh_keywords.json`)
- `lint [--all]` — the whole Lint: `wiki.py lint` and `stats`, then `aliases`, `links --apply`,
  `contradictions`, `phrases` across raw/

---

## 6. Ground rules
- raw/ is read-only (§1). The wiki is yours; the schema (this file) is shared — propose changes,
  and when agreed, edit it and log a `schema` entry.
- Never invent facts or sources. Unsourced = mark as inference or open question.
- Prefer updating existing pages over creating near-duplicates; search first.
- Keep `updated:` dates accurate. Today's date comes from the environment, not memory.
- Personal material stays in this vault. The journal never leaves it (jev.py skips it), nor do the
  folders `tools/private.json` closes: `{"raw/letters": true}` closes a folder, `false` opens one the
  tools took for a journal. Excerpts of other raw notes and wiki pages go to Jev through `tools/jev.py`
  once the human agrees (write the date here when they do). Anything else external, web search
  queries included, needs the human's say-so.
