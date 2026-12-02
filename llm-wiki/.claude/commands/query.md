---
description: Answer a question from the wiki, with citations; optionally file the answer as an analysis page
argument-hint: "<question>"
---
Follow the **Query** workflow in CLAUDE.md §3 exactly, starting with `jev.py query`.

Question: $ARGUMENTS

If the question ends with "file it", file the answer under wiki/analyses/ without asking.
Log the query in wiki/log.md only if you filed a page or changed the wiki.
