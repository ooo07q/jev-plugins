#!/usr/bin/env python3
"""Which skills and tool servers does this request need? Jev judges each one, code decides.

  judge.py   stdin  {"request", "recent": [], "reply", "cwd", "items": [{"id", "text"}]}
             stdout {"scores": {id: 0..1}, "tokens", "ms"} or {"error"}
Python 3.9, stdlib only. Writes one line per call to ~/.claude/jev-tools-filter/log.jsonl (JEV_TOOLS_FILTER_LOG=off: none).
"""
import concurrent.futures, json, os, re, ssl, sys, time, urllib.error, urllib.request

URL, MODEL = "https://api.typesafe.ai/v1/systemone", "jev-latest"
KEY_FILE = os.path.expanduser("~/.config/typesafe/api_key")
TIMEOUT_S = 6
REQUEST_CHARS, RECENT, RECENT_CHARS, REPLY_CHARS, PROJECT_CHARS = 12_000, 2, 1_500, 1_500, 800
ITEM_CHARS = 700          # of a description: what it is and when to use it come first
SHORTLIST = 5             # re-asked after the Choice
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


def build_state(d):
    """model-auto-switch's own state: recent prompts and the last reply come from the transcript, so a resumed session has them."""
    import glob
    found_route = [p for p in [os.path.expanduser("~/.claude/skills/model-auto-switch/scripts")]
                   + sorted(glob.glob(os.path.expanduser("~/.claude/plugins/cache/*/model-auto-switch/*/skills/model-auto-switch/scripts")))[::-1]
                   if os.path.exists(os.path.join(p, "route.py"))]
    if not found_route:                                  # model-auto-switch not installed: the request and what the caller sent
        return build_state_own(d)
    sys.path.insert(0, found_route[0])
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
    s = {"request": redact(shorten(d["request"], REQUEST_CHARS))}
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
    req = urllib.request.Request(URL, data=json.dumps({"model": MODEL, "state": state, "questions": questions}).encode(),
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


def brief(t):
    """The first sentence of what it does, and the sentence that says when to use it."""
    one = t.split("\n")[0]
    m = re.match(r"^(.{20,200}?[.。!?！？])(\s|$)", one)
    first = m.group(1) if m else one[:200]
    w = re.search(r"((Use (this|it|when|whenever)|Also use when|Triggers? on|Make sure to use|[-–] When )[^.。]{10,260}[.。]?)", t)
    return first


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
    # a Choice splits its probability when two are needed: the top few are re-asked one by one, as in the cookbook's second call
    top = [x for x in sorted(items, key=lambda x: -float(pr.get(x["id"], 0)))[:SHORTLIST] if float(pr.get(x["id"], 0)) >= 0.01]
    scores = {x["id"]: 0.0 for x in items}
    if top:
        got2 = ask(state, {"i%d" % n: question(x) for n, x in enumerate(top)})
        for n, x in enumerate(top):
            scores[x["id"]] = round(float(got2["answers"]["i%d" % n]["noul"]), 3)
        tokens += (got2.get("usage") or {}).get("input_tokens", 0)
    return {"scores": scores, "tokens": tokens + EXTRA[0], "ms": int((time.time() - t0) * 1000), "pick": {k: round(float(v), 3) for k, v in pr.items()}}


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
    except Exception as e:                       # no answer is never "not needed": the caller then hides nothing
        print(json.dumps({"error": str(e)[:200]}))
