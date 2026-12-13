"""The part of a session that bears on one request, chosen by Jev, written to a
file a subagent can read.

Every turn of the session (the person's message and the reply to it, no tool
output) is shown to Jev as a short extract; Jev says whether it holds something
the request needs. Turns at or above the threshold are written out in full, with
the pictures the person attached saved beside the file. Thresholds: 0.8, then
0.7, 0.6, 0.5 while too little was found.
"""
import base64
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

AUTOMATED = ("[SYSTEM NOTIFICATION", "<task-notification>", "<agent-message",
             "[Subagent hand-back]", "<system-reminder", "<local-command", "<command-name>/model",
             "<command-name>/effort", "<command-name>/reload")
THRESHOLDS = (0.8, 0.7, 0.6, 0.5)
ENOUGH_TURNS = 4            # fewer than this at one threshold -> try the next one
CHUNK = 12                  # turns per Jev request
THREADS = 12
PERSON_EXTRACT = 1200       # characters of the person's message Jev sees
REPLY_HEAD, REPLY_TAIL = 300, 900
MAX_FILE_CHARS = 400_000    # guard against a runaway file only; not a target
PART_CHARS = 30_000         # one file a subagent can read in one go; longer context is split
EXT = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}


def read_turns(path, before_line=None):
    """[{person, reply, images:[(media_type, b64)], line}] for the whole session."""
    turns, cur = [], None
    with open(path, encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f):
            if before_line is not None and i >= before_line:
                break
            head = line[:300]
            if '"type":"user"' not in head and '"type":"assistant"' not in line[:2000] and '"type":"user"' not in line[:2000]:
                if '"type":"assistant"' not in line and '"type":"user"' not in line:
                    continue
            if '"tool_result"' in line and '"type":"text"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict) or e.get("isSidechain") or e.get("isMeta"):
                continue
            c = (e.get("message") or {}).get("content")
            if e.get("type") == "user":
                if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
                    continue
                text = c if isinstance(c, str) else "\n".join(
                    b.get("text", "") for b in (c or []) if isinstance(b, dict) and b.get("type") == "text")
                text = text.strip()
                if not text or any(m in text[:400] for m in AUTOMATED) or text.startswith("[Request interrupted"):
                    continue
                imgs = [(b["source"].get("media_type"), b["source"].get("data")) for b in (c if isinstance(c, list) else [])
                        if isinstance(b, dict) and b.get("type") == "image" and (b.get("source") or {}).get("type") == "base64"]
                cur = {"person": text, "reply": "", "images": imgs, "line": i,
                       "summary": text.startswith("This session is being continued")}
                turns.append(cur)
            elif e.get("type") == "assistant" and cur is not None and isinstance(c, list):
                t = "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text").strip()
                if t:
                    cur["reply"] = (cur["reply"] + "\n\n" + t).strip()
    return turns


def extract(t):
    p = t["person"]
    p = p[:PERSON_EXTRACT * (3 if t["summary"] else 1)]
    r = t["reply"]
    r = r if len(r) <= REPLY_HEAD + REPLY_TAIL else r[:REPLY_HEAD] + " […] " + r[-REPLY_TAIL:]
    return {"person": p, "reply": r} if r else {"person": p}


def questions(keys):
    return {k: {
        "type": "noul",
        "instructions": "Does `turns.%s` hold something a helper needs in order to handle `request` well?" % k,
        "criteria": {
            "true": "It states a decision, preference, rule, constraint, rejection, finding, or a "
                    "description of the very thing `request` is about, or the person's own words on "
                    "that subject, including standing rules for how the work must be done.",
            "false": "It is about a different subject, or is only procedure (go on, check, run it, "
                     "thanks), and nothing in it would change how `request` is handled.",
        }} for k in keys}


def judge(turns, request, ask, redact):
    """Adds t['p'] (Jev's probability) to every turn. Returns (requests, input_tokens, failed)."""
    chunks = [turns[i:i + CHUNK] for i in range(0, len(turns), CHUNK)]
    used = [0, 0, 0]

    def one(ch):
        keys = ["t%d" % n for n in range(len(ch))]
        state = {"request": redact(request[:6000]),
                 "turns": {k: {a: redact(b) for a, b in extract(t).items()} for k, t in zip(keys, ch)}}
        try:
            r = ask(state, questions(keys))
            for k, t in zip(keys, ch):
                t["p"] = float(r["answers"][k]["noul"])
            used[0] += 1
            used[1] += (r.get("usage") or {}).get("input_tokens") or 0
        except Exception:
            used[2] += 1
            for t in ch:
                t.setdefault("p", None)

    with ThreadPoolExecutor(THREADS) as ex:
        list(ex.map(one, chunks))
    return used


def select(turns):
    """The turns to keep and the threshold used: 0.8, or the first lower one that finds enough."""
    judged = [t for t in turns if t.get("p") is not None]
    for th in THRESHOLDS:
        keep = [t for t in judged if t["p"] >= th]
        if len(keep) >= ENOUGH_TURNS:
            return keep, th
    return keep, THRESHOLDS[-1]


def write(turns, th, out_dir, name, redact, total_turns):
    os.makedirs(out_dir, exist_ok=True)
    img_dir = os.path.join(out_dir, name + "-images")
    parts, size, n_img = [], 0, 0
    for t in turns:
        refs = []
        for mt, data in t["images"]:
            if not data or mt not in EXT:
                continue
            os.makedirs(img_dir, exist_ok=True)
            n_img += 1
            ip = os.path.join(img_dir, "turn%d-%d.%s" % (t["line"], n_img, EXT[mt]))
            with open(ip, "wb") as f:
                f.write(base64.b64decode(data))
            refs.append(ip)
        body = "## %s (Jev %.2f)\n\n### Person\n\n%s\n" % (
            "Summary of an earlier part" if t["summary"] else "Turn", t["p"], redact(t["person"]))
        if refs:
            body += "\nPictures attached to this message (open them with Read):\n" + "\n".join("- " + r for r in refs) + "\n"
        if t["reply"]:
            body += "\n### Assistant\n\n%s\n" % redact(t["reply"])
        if size + len(body) > MAX_FILE_CHARS and parts:
            continue
        parts.append(body); size += len(body)
    head = ("# What this session holds on the request (chosen by Jev, word for word, oldest first)\n\n"
            "%d of the session's %d turns scored %.1f or higher for bearing on the request. Tool output is "
            "left out; later turns override earlier ones where they disagree.\n\n" % (len(parts), total_turns, th))
    files, buf = [], ""
    for body in parts:                       # split so each file can be read in one go
        if buf and len(buf) + len(body) > PART_CHARS:
            files.append(buf); buf = ""
        buf += body + "\n"
    if buf:
        files.append(buf)
    paths = []
    for old in os.listdir(out_dir):          # parts left by an earlier request in this session
        if re.fullmatch(re.escape(name) + r"(-\d+)?\.md", old):
            os.remove(os.path.join(out_dir, old))
    for n, text in enumerate(files):
        out = os.path.join(out_dir, name + ("" if n == 0 else "-%d" % (n + 1)) + ".md")
        with open(out, "w", encoding="utf-8") as f:
            f.write((head if n == 0 else "# Part %d of %d\n\n" % (n + 1, len(files))) + text)
        paths.append(out)
    return paths, size, n_img


def build(path, request, session, ask, redact, out_dir, before_line=None):
    """Returns a dict describing the file, or None when the session has nothing to offer."""
    t0 = time.time()
    turns = read_turns(path, before_line)
    if turns and turns[-1]["person"].strip()[:200] == request.strip()[:200]:
        cur = turns.pop()            # the request itself: keep only its pictures
    else:
        cur = None
    if not turns:
        return None
    t1 = time.time()
    reqs, tokens, failed = judge(turns, request, ask, redact)
    keep, th = select(turns)
    if cur and cur["images"]:
        cur["p"] = 1.0; cur["reply"] = ""; keep = keep + [cur]
    if not keep:
        return None
    name = re.sub(r"[^A-Za-z0-9_-]", "", session or "session")[:64]
    paths, size, n_img = write(keep, th, out_dir, name, redact, len(turns))
    return {"paths": paths, "chars": size, "turns": len(keep), "of": len(turns), "threshold": th, "images": n_img,
            "jev_requests": reqs, "jev_input_tokens": tokens, "jev_failed": failed,
            "read_s": round(t1 - t0, 2), "total_s": round(time.time() - t0, 2)}
