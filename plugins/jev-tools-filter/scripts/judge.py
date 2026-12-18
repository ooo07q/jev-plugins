#!/usr/bin/env python3
"""Which skills and tool servers does this request need? Jev judges each one, code decides.

  judge.py   stdin  {"request", "recent": [], "reply", "cwd", "items": [{"id", "text"}]}
             stdout {"scores": {id: 0..1}, "tokens", "ms"} or {"error"}
Python 3.9, stdlib only. Writes one line per call to ~/.claude/jev-tools-filter/log.jsonl (JEV_TOOLS_FILTER_LOG=off: none).
"""
import concurrent.futures, json, os, re, ssl, sys, time, urllib.error, urllib.request

URL, MODEL = "https://api.typesafe.ai/v1/systemone", "jev-latest"
KEY_FILE = os.path.expanduser("~/.config/typesafe/api_key")
TIMEOUT_S = 3.5
REQUEST_CHARS, RECENT, RECENT_CHARS, REPLY_CHARS, PROJECT_CHARS = 12_000, 2, 1_500, 1_500, 800
ITEM_CHARS = 700          # of a description: what it is and when to use it come first
FLOOR = 0.01              # re-asked after the Choice: every option Jev gives a real chance, however many that is (the Choice is
                          # peaked: a needed skill can score 0.01 under a 0.47, so a cut relative to the top one loses it)
COMPARE_BY = 2.5          # seconds already spent after which the comparison is left out (the hook waits 4 in all)
BATCH = 40                # items per request (a request holds 64k tokens)

SECRETS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), "[REDACTED]"),
    (re.compile(r"\b(sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[abpr]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,})"), "[REDACTED]"),
    (re.compile(r"(?i)\b((?:api[_-]?key|secret|token|password|passwd|bearer)\s*[:=]\s*)[^\s'\"]{6,}"), r"\1[REDACTED]"),
]


def redact(t):
    for rx, to in SECRETS:
        t = rx.sub(to, t)
    return t


def cut(t, n):
    """Head and tail: a long paste's instruction is at one of its ends."""
    return t if len(t) <= n else t[: n // 2] + "\n[…]\n" + t[-(n // 2):]


def route_dir(home=None):
    """Folder of the route.py Claude Code runs: the installed model-auto-switch, else the one next to this
    plugin in the repo (--plugin-dir), else the highest cached version. None when it is not installed."""
    import glob
    home = home or os.path.expanduser("~")
    sub = os.path.join("skills", "model-auto-switch", "scripts")
    has = lambda p: os.path.exists(os.path.join(p, "route.py"))
    try:
        with open(os.path.join(home, ".claude", "plugins", "installed_plugins.json"), encoding="utf-8") as f:
            plugins = json.load(f).get("plugins", {})
        for name, installs in plugins.items():
            if name.split("@")[0] == "model-auto-switch":
                for install in installs:
                    p = os.path.join(install.get("installPath", ""), sub)
                    if has(p):
                        return p
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    sibling = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "model-auto-switch", sub))
    if has(sibling):
        return sibling
    cached = [p for p in glob.glob(os.path.join(home, ".claude", "plugins", "cache", "*", "model-auto-switch", "*", sub)) if has(p)]
    version = lambda p: [int(x) if x.isdigit() else -1 for x in os.path.basename(p.split(os.sep + sub)[0]).split(".")]
    return max(cached, key=version) if cached else None


def build_state(d):
    """model-auto-switch's own state: recent prompts and the last reply come from the transcript, so a resumed session has them."""
    import glob
    found_route = route_dir()
    if not found_route:                                  # model-auto-switch not installed: the request and what the caller sent
        return build_state_own(d)
    sys.path.insert(0, found_route)
    import route
    sid = (sys.argv + ["", "", ""])[2]
    found = glob.glob(os.path.expanduser("~/.claude/projects/*/%s.jsonl" % sid)) if sid else []
    recent, reply = (d.get("recent") or []), (d.get("reply") or "")
    if found:
        prompts, last, _ = route.read_transcript(found[0])
        recent, reply = [x for x in prompts if x.strip() != d["request"].strip()][-2:], last or ""
    return route.build_state(shorten(d["request"], REQUEST_CHARS), recent, reply, d.get("cwd") or None)


PASTE = re.compile(r"<pasted_content[^>]*>(.*?)</pasted_content[^>]*>", re.S)
CAND = re.compile(r"([?？]\s*$|→|->|幫|請|麻煩|給我|我要|我想|想要|能不能|可不可以|可以.{0,6}嗎|要不要|你(可以|能|幫|再|先)|順便|然後|接著|再把|^\s*[（(]?\s*(把|用|將|改|寫|做|存|整理|輸出|轉|翻|畫|設定|排程|列出|找出|看一下|照|重寫|每(天|週|周|月))"
                  r"|^\s*(please|can you|could you|summari[sz]e|turn|make|convert|export|save|plot|draw|write|rewrite|translate|list|find|fix|schedule|put|add|create|build|show)\b|\b(i want|i need)\b"
                  r"|(して|ください|たい|てほしい|にして|直して))", re.I | re.M)


def material(t):
    """What a pasted block is, in one line: worked out here, no tokens."""
    lines = [l for l in t.split("\n") if l.strip()]
    if not lines:
        return "empty"
    head = t.lstrip()[:1]
    commas = sum(1 for l in lines[:200] if l.count(",") >= 2) / min(len(lines), 200)
    codey = sum(1 for l in lines[:300] if re.search(r"(^\s*(function|const|let|var|def|class|import|return|if|for)\b|[;{}]\s*$|=>)", l)) / min(len(lines), 300)
    heads = [l.strip("# ").strip() for l in lines if l.startswith("#")][:8]
    cjk = len(re.findall(r"[぀-ヿ]", t[:5000])), len(re.findall(r"[一-鿿]", t[:5000]))
    if head in "[{" and len(lines) <= 3:
        kind = "JSON data"
    elif commas > .6:
        kind = "CSV table, columns: " + lines[0][:120]
    elif codey > .3:
        kind = "program code"
    elif heads:
        kind = "Markdown document, headings: " + " | ".join(h[:40] for h in heads)
    else:
        kind = "plain text"
    lang = "Japanese" if cjk[0] > 50 else "Chinese" if cjk[1] > 50 else "mostly Latin script"
    return "%s; %s; %d characters, %d lines" % (kind, lang, len(t), len(lines))


SPOKEN = re.compile(r"(幫我|幫忙|請你|麻煩你?|給我|我要|我想|你(可以|能|幫|再|先)|能不能|可不可以|順便|然後|please|can you|could you|i want|i need|ください|てほしい|たい)", re.I)


def candidates(t, most=60):
    """Lines that could be a request; when there are many, the ones that stand alone as a paragraph or speak to the assistant first."""
    lines, out, fence = t.split("\n"), [], False
    for i, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        s = line.strip()
        if fence or not (2 <= len(s) <= 200) or not CAND.search(s):
            continue
        alone = (i == 0 or not lines[i - 1].strip()) and (i + 1 >= len(lines) or not lines[i + 1].strip())
        out.append((-(2 * alone + 2 * len(SPOKEN.findall(s))), i, s))
    keep = sorted(out)[:most]
    return [s for _, _, s in sorted(keep, key=lambda x: x[1])]


def pick_lines(typed_hint, lines, keep=4):
    """Many candidate lines: Jev picks which read as the person's own request (one Choice; each line's probability)."""
    if len(lines) <= keep:
        return lines, 0
    lines = lines[:60]
    opts = {"none": "None of these lines is the person asking the assistant for something."}
    opts.update({"l%d" % i: x[:200] for i, x in enumerate(lines)})
    got = ask({"note": typed_hint[:300]}, {"who": {"type": "choice",
        "instructions": "These lines come from one long message to an assistant. Most are pasted material. Which line is the person themselves asking the assistant to do something?",
        "criteria": opts}})
    pr = got["answers"]["who"].get("probabilities", {})
    top = [k for k, v in sorted(pr.items(), key=lambda kv: -kv[1]) if k != "none" and v >= 0.05][:keep]
    return [lines[int(k[1:])] for k in sorted(top, key=lambda k: int(k[1:]))], (got.get("usage") or {}).get("input_tokens", 0)


EXTRA = [0]


def shorten(t, n):
    """Every message, short or long, becomes: what the person typed, what the pasted material is, and the lines in it that ask for something."""
    pastes = PASTE.findall(t)
    if pastes:
        typed, mat = PASTE.sub("\n[pasted]\n", t), "\n\n".join(pastes)
    else:                                              # no marks: the first and last paragraphs stand in for what was typed
        paras = [p for p in re.split(r"\n\s*\n", t) if p.strip()]
        typed = (paras[0][:300] + "\n[…]\n" + paras[-1][-300:]) if len(paras) > 1 else t[:300] + "\n[…]\n" + t[-300:]
        mat = t
    typed = cut(typed, 3_000)
    lines, tok = pick_lines(typed, [x for x in candidates(mat) if x not in typed])
    EXTRA[0] += tok
    out = typed + "\n\n[pasted material: " + material(mat) + "]"
    if lines:
        out += "\n[lines inside it that may be requests:]\n" + "\n".join(lines)
    return out


def build_state_own(d):
    s = {"request": redact(cut(d["request"], REQUEST_CHARS))}
    recent = [redact(cut(x, RECENT_CHARS)) for x in (d.get("recent") or [])[-RECENT:] if x.strip()]
    if recent:
        s["recent_requests"] = recent
    if (d.get("reply") or "").strip():
        s["last_reply"] = redact(d["reply"][-REPLY_CHARS:])
    for n in ("CLAUDE.md", "README.md"):
        p = os.path.join(d.get("cwd") or "", n)
        if d.get("cwd") and os.path.exists(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                s["project"] = redact(f.read(PROJECT_CHARS))
            break
    return s


def question(item):
    return {
        "type": "noul",
        "instructions": {
            "capability": item["text"][:ITEM_CHARS],
            "question": "Will the assistant use this `capability` while it carries out `request`? A `request` that "
                        "continues or answers earlier work ('continue', 'yes', 'do 2') means the work in "
                        "`recent_requests` and `last_reply`.",
        },
        "criteria": {
            "true": "The request names it, asks for what it produces, or includes a step it was made for: the "
                    "kind of work, file type, app or service in its description is part of what must be done now.",
            "false": "The work is done without it. A shared word, the same project, or the topic merely being "
                     "mentioned, quoted or discussed is not use.",
        },
    }


def api_key():
    k = os.environ.get("TYPESAFE_API_KEY", "").strip()
    if not k and os.path.exists(KEY_FILE):
        with open(KEY_FILE) as f:
            k = f.read().strip()
    if not k:
        raise RuntimeError("no API key")
    return k


def context():
    c = ssl.create_default_context()
    return c if c.get_ca_certs() or ssl.get_default_verify_paths().cafile else ssl.create_default_context(cafile="/etc/ssl/cert.pem")


def ask(state, questions):
    test = os.environ.get("JEV_TOOLS_FILTER_TEST", "")   # tests only: "down" fails at once, "slow" outlasts the hook's 4 s; nothing is sent
    if test.startswith("/"):                             # a path: down while that file exists (one turn of a running session)
        test = "down" if os.path.exists(test) else ""
    if test == "down":
        raise RuntimeError("Jev test: down")
    if test == "slow":
        time.sleep(10)
        raise RuntimeError("Jev test: slow")
    req =urllib.request.Request(URL, data=json.dumps({"model": MODEL, "state": state, "questions": questions}).encode(),
                                 headers={"Authorization": "Bearer " + api_key(), "Content-Type": "application/json"})
    err = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S, context=context()) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            err = "HTTP %d" % e.code
            if e.code != 429 and e.code < 500:
                break
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            err = type(e).__name__
        time.sleep(0.4 * (1 - attempt))
    raise RuntimeError("Jev " + str(err))


# A sentence ends at 。！？ (Chinese runs on without a space) or at .!? before a space; a dot inside a file name
# (CLAUDE.md, route.py) or a version does not end it.
FIRST = re.compile(r"^(.{20,200}?(?:[。！？]|[.!?](?=\s|$)))")
WHEN = re.compile(r"((?:Use (?:this|it|when|whenever)|Also use when|Triggers? on|Make sure to use|[-–] When |使用時機|適用於|觸發詞)"
                  r"(?:[^.。]|\.(?=\S)){10,260}[.。]?)")


def brief(t):
    """The first sentence of what it does, and the sentence that says when to use it."""
    one = t.split("\n")[0]
    m = FIRST.match(one)
    first = m.group(1) if m else one[:200]
    w = WHEN.search(t)
    return first + (" " + w.group(1).lstrip("-– ").strip() if w and w.group(1) not in first else "")


def pick(d):
    """One Choice over everything hidden (plus "none"): each option's probability is its score."""
    t0, state, items = time.time(), build_state(d), d["items"]
    opts = {"none": "The request needs none of the other options: the work is done without them."}
    for x in items:
        opts[x["id"]] = brief(x["text"])
    got = ask(state, {"pick": {"type": "choice",
        "instructions": "Which `capability` will the assistant most need while it carries out `request`? A `request` that "
                        "continues or answers earlier work ('continue', 'yes', 'do 2') means the work in "
                        "`recent_requests` and `last_reply`.",
        "criteria": opts}})
    pr = got["answers"]["pick"].get("probabilities", {})
    tokens = (got.get("usage") or {}).get("input_tokens", 0)
    # a Choice splits its probability when several are needed: every option close to the top one is re-asked on its own,
    # as in the cookbook's second call; how many depends on the request, not on a fixed number
    ranked = sorted(items, key=lambda x: -float(pr.get(x["id"], 0)))
    top = [x for x in ranked if float(pr.get(x["id"], 0)) >= FLOOR]   # no count cap: relevance alone decides
    scores = {x["id"]: 0.0 for x in items}
    if top:
        got2 = ask(state, {"i%d" % n: question(x) for n, x in enumerate(top)})
        for n, x in enumerate(top):
            scores[x["id"]] = round(float(got2["answers"]["i%d" % n]["noul"]), 3)
        tokens += (got2.get("usage") or {}).get("input_tokens", 0)
    out = {"pick": {k: round(float(v), 3) for k, v in pr.items()}, "shortlist": len(top)}
    passed = [x for x in top if scores[x["id"]] >= PASS and x["id"].startswith("skill:")]   # skills only: a tool is not their rival
    # the comparison is a refinement: slow or failing, it is skipped (all that passed stay), so it never costs the whole verdict
    if len(passed) >= 2 and time.time() - t0 < COMPARE_BY:
        try:
            kept, tok3, win = compare(state, passed)
            out["before"] = {x["id"]: scores[x["id"]] for x in passed}
            for x in passed:
                if x["id"] not in kept:
                    scores[x["id"]] = min(scores[x["id"]], LOSER)   # a one-line hint, not hidden: the comparison sometimes picks the wrong winner
            tokens += tok3
            out["compare"] = win
        except Exception as e:
            out["compare"] = "skipped: " + str(e)[:60]
    out.update({"scores": scores, "tokens": tokens + EXTRA[0], "ms": int((time.time() - t0) * 1000),
                "briefs": {x["id"]: brief(x["text"]) for x in items if scores[x["id"]] >= PASS}})
    return out


PASS = 0.2                # what the hook shows at all (hooks/register.ts SKILL_AT); a one-line hint below FULL_AT there
LOSER = 0.45              # what the comparison leaves a skill it did not keep: under FULL_AT (0.5), so the hook shows one line


def compare(state, passed):
    """Several passed: when they do the same kind of work, Jev picks the one that fits best; when they do different
    parts of the work, all stay. Returns the ids kept, the tokens, and what Jev chose."""
    opts = {"several": "They do different parts of this work: more than one of them is needed."}
    for x in passed:
        opts[x["id"]] = brief(x["text"])
    got = ask(state, {"fit": {"type": "choice",
        "instructions": "Each option is a capability the assistant could use for `request` (the work in `recent_requests` "
                        "and `last_reply` when it only continues them). Which one fits this work best? Choose `several` "
                        "only when the work has parts that need different ones; two that do the same kind of work are not several.",
        "criteria": opts}})
    pr = {k: float(v) for k, v in got["answers"]["fit"].get("probabilities", {}).items()}
    tok = (got.get("usage") or {}).get("input_tokens", 0)
    ids = [x["id"] for x in passed]
    win = max(ids, key=lambda i: pr.get(i, 0))
    if pr.get("several", 0) >= pr.get(win, 0):
        return set(ids), tok, "several"
    return {i for i in ids if pr.get(i, 0) >= pr[win] / 2}, tok, win


def judge(d):
    if (sys.argv + [""])[1] in ("prompt", "skills"):
        return pick(d)
    t0, state, items = time.time(), build_state(d), d["items"]
    parts = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    scores, tokens = {}, 0
    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        for part, got in zip(parts, ex.map(lambda p: ask(state, {"i%d" % n: question(x) for n, x in enumerate(p)}), parts)):
            for n, x in enumerate(part):
                scores[x["id"]] = round(float(got["answers"]["i%d" % n]["noul"]), 3)
            tokens += (got.get("usage") or {}).get("input_tokens", 0)
    return {"scores": scores, "tokens": tokens, "ms": int((time.time() - t0) * 1000)}


if __name__ == "__main__":
    try:
        d = json.load(sys.stdin)
        out = judge(d)
        home = os.path.expanduser("~/.claude/jev-tools-filter")        # the log holds names and numbers, never the conversation
        if os.environ.get("JEV_TOOLS_FILTER_LOG") != "off":
            os.makedirs(home, exist_ok=True)
            with open(home + "/log.jsonl", "a") as f:
                f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "for": (sys.argv + ["", ""])[1], "session": (sys.argv + ["", ""])[2],
                                    "asked": len(d["items"]), "needed": [i["id"] for i in d["items"] if out["scores"][i["id"]] >= i.get("at", 0.2)],
                                    "tokens": out["tokens"], "ms": out["ms"]}) + "\n")
        print(json.dumps(out))
    except Exception as e:                       # no answer: the caller changes nothing this turn and asks again next prompt
        print(json.dumps({"error": str(e)[:200]}))
        try:                                     # failures are logged too: one line, the error's kind, no conversation
            if os.environ.get("JEV_TOOLS_FILTER_LOG") != "off":
                home = os.path.expanduser("~/.claude/jev-tools-filter")
                os.makedirs(home, exist_ok=True)
                with open(home + "/log.jsonl", "a") as f:
                    f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "for": (sys.argv + ["", ""])[1], "session": (sys.argv + ["", "", ""])[2],
                                        "error": str(e)[:80]}) + "\n")
        except Exception:
            pass
