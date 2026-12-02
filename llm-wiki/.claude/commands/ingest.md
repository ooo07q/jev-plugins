---
description: Ingest a raw source into the wiki (summary page + entity/concept updates + log)
argument-hint: "[path under raw/ — omit to take the top of jev.py triage]"
---
Follow the **Ingest** workflow in CLAUDE.md §3 exactly, Jev steps included.

Source: $ARGUMENTS

No path given: offer the top few units of `python3 tools/jev.py triage` (take the first in batch mode).
"batch" or "all": ingest each in turn without pausing for takeaways, then one combined report.
