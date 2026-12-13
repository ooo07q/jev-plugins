#!/usr/bin/env python3
"""model-auto-switch: Jev judges each prompt, code picks a model and an effort.

  route.py --hook                 UserPromptSubmit hook (JSON on stdin)
  route.py "prompt" [--explain | --json]
  route.py on | off | status      kill switch (also MODEL_AUTO_SWITCH=off)

The hook adds context only when the verdict differs from the session:
  another model  -> "jev-<model>-<effort>: delegate to a subagent"
  same model, another effort -> "jev-<model>-<effort>: invoke skill jev-effort-<effort>"
  the session's own model at medium effort -> nothing.
Models: haiku / sonnet / opus x low / medium / high, and fable / medium for open problems.
Python 3.9, stdlib only. Wording and thresholds live in questions.py.
"""
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from typing import List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import questions as Q  # noqa: E402
import context as CTX  # noqa: E402

HOME_DIR = os.path.expanduser("~/.claude/model-auto-switch")
LOG_PATH = os.path.join(HOME_DIR, "log.jsonl")
OFF_PATH = os.path.join(HOME_DIR, "off")
KEY_FILE = os.path.expanduser("~/.config/typesafe/api_key")
TIMEOUT_S = 8


# ------------------------------------------------------------- context

SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\b(sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|"
               r"xox[abpr]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,})"),
    re.compile(r"(?i)\b((?:api[_-]?key|secret|token|password|passwd|bearer)\s*[:=]\s*)[^\s'\"]{6,}"),
]


def redact(text: str) -> str:
    text = SECRET_PATTERNS[0].sub("[REDACTED]", text)
    text = SECRET_PATTERNS[1].sub("[REDACTED]", text)
    return SECRET_PATTERNS[2].sub(lambda m: m.group(1) + "[REDACTED]", text)


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content
                         if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _tail_entries(path: str, nbytes: int):
    """Transcript entries (dicts) in the last nbytes of the file. A read that
    starts mid-file drops its first, partial line."""
    with open(path, "rb") as f:
        start = max(0, os.path.getsize(path) - nbytes)
        f.seek(start)
        lines = f.read().decode("utf-8", errors="replace").splitlines()
    if start:
        lines = lines[1:]
    out = []
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict):
            out.append(e)
    return out


def read_transcript(path: Optional[str]):
    """The user's recent prompts, the last assistant reply, and the model of
    that reply. Reads only the tail of the file."""
    prompts, reply, model = [], "", None
    if not path or not os.path.exists(path):
        return prompts, reply, model
    for e in _tail_entries(path, 3_000_000):
        if e.get("isSidechain") or e.get("isMeta"):
            continue
        msg = e.get("message") or {}
        if e.get("type") == "user":
            t = _text_of(msg.get("content")).strip()
            if t and not t.startswith("<") and not t.startswith("[Request interrupted"):
                prompts.append(t)
        elif e.get("type") == "assistant":
            model = msg.get("model") or model
            t = _text_of(msg.get("content")).strip()
            if t:
                reply = t
    return prompts, reply, model


def write_excerpt(path: Optional[str], session: Optional[str], request: str,
                  entries=None) -> Optional[str]:
    """The recent conversation, verbatim, in a file a subagent can read: the
    person's messages and the assistant's replies (no tool output), newest kept
    when it does not all fit. Returns the file's path, or None."""
    if entries is None:
        if not path or not os.path.exists(path):
            return None
        entries = _tail_entries(path, Q.EXCERPT_TAIL_BYTES)
    turns = []
    for e in entries:
        if e.get("isSidechain") or e.get("isMeta"):
            continue
        msg = e.get("message") or {}
        t = _text_of(msg.get("content")).strip()
        if not t:
            continue
        if e.get("type") == "user":
            if any(m in t[:400] for m in AUTOMATED) or t.startswith("[Request interrupted"):
                continue
            summary = t.startswith("This session is being continued")
            cap = Q.EXCERPT_SUMMARY_CHARS if summary else Q.EXCERPT_USER_CHARS
            turns.append(("Earlier part of the conversation, summarised" if summary else "Person", t[:cap]))
        elif e.get("type") == "assistant":
            if turns and turns[-1][0] == "Assistant":   # text between tool calls: one reply
                turns[-1] = ("Assistant", (turns[-1][1] + "\n\n" + t)[-Q.EXCERPT_REPLY_CHARS:])
            else:
                turns.append(("Assistant", t[-Q.EXCERPT_REPLY_CHARS:]))
    if turns and turns[-1][0] == "Person" and turns[-1][1].strip()[:200] == request.strip()[:200]:
        turns.pop()                                      # the request itself goes in the brief
    kept, total = [], 0
    for who, t in reversed(turns):
        if total + len(t) > Q.EXCERPT_CHARS and kept:
            break
        kept.append((who, t)); total += len(t)
    if not kept:
        return None
    body = ("# Conversation so far (verbatim, oldest first; tool output left out)\n\n"
            + "\n\n".join("## %s\n\n%s" % (w, redact(t)) for w, t in reversed(kept)) + "\n")
    d = os.path.join(HOME_DIR, "context")
    os.makedirs(d, exist_ok=True)
    out = os.path.join(d, "%s.md" % re.sub(r"[^A-Za-z0-9_-]", "", session or "session")[:64])
    with open(out, "w", encoding="utf-8") as f:
        f.write(body)
    return out


def session_context(path: Optional[str]) -> Optional[int]:
    """Tokens the session's last request read (input + cache read + cache write):
    what every further request in this session pays to re-read."""
    if not path or not os.path.exists(path):
        return None
    for e in reversed(_tail_entries(path, 1_000_000)):
        if e.get("type") == "assistant" and not e.get("isSidechain"):
            u = (e.get("message") or {}).get("usage") or {}
            n = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens",
                                             "cache_creation_input_tokens"))
            if n:
                return n
    return None


PATH_RE = re.compile(r"[\w./~-]*[\w-]+\.[A-Za-z0-9]{1,6}\b|[\w.~-]+/[\w./-]+")


def mentioned_files(request: str, cwd: str) -> List[dict]:
    out, seen = [], set()
    for m in PATH_RE.findall(request):
        p = os.path.expanduser(m)
        p = p if os.path.isabs(p) else os.path.join(cwd, p)
        if p in seen or not os.path.exists(p):
            continue
        seen.add(p)
        item = {"path": m}
        if os.path.isdir(p):
            item["entries"] = len(os.listdir(p))
        else:
            item["kb"] = round(os.path.getsize(p) / 1024, 1)
            try:
                with open(p, "rb") as f:
                    item["lines"] = f.read(5_000_000).count(b"\n")
            except OSError:
                pass
        out.append(item)
        if len(out) >= Q.MAX_FILES:
            break
    return out


def project_context(cwd: str) -> str:
    for name in ("CLAUDE.md", "README.md"):
        p = os.path.join(cwd, name)
        if os.path.exists(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                return f.read(Q.PROJECT_CHARS)
    return ""


def build_state(request: str, recent: List[str] = (), last_reply: str = "",
                cwd: Optional[str] = None) -> dict:
    """Fields are left out when empty: an empty field reads as a signal."""
    state = {"request": redact(request[:Q.REQUEST_CHARS])}
    recent = [r for r in recent if r.strip() != request.strip()][-Q.RECENT_REQUESTS:]
    if recent:
        state["recent_requests"] = [redact(r[:Q.RECENT_CHARS]) for r in recent]
    if last_reply:
        state["last_reply"] = redact(last_reply[-Q.LAST_REPLY_CHARS:])
    if cwd:
        proj = project_context(cwd)
        if proj:
            state["project"] = redact(proj)
        files = mentioned_files(request, cwd)
        if files:
            state["mentioned_files"] = files
    return state


# ----------------------------------------------------------------- Jev

def ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    if ctx.get_ca_certs() or ssl.get_default_verify_paths().cafile:
        return ctx
    for path in ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem"):
        if os.path.exists(path):
            return ssl.create_default_context(cafile=path)
    return ctx


def api_key() -> str:
    k = os.environ.get("TYPESAFE_API_KEY", "").strip()
    if not k and os.path.exists(KEY_FILE):
        with open(KEY_FILE) as f:
            k = f.read().strip()
    if not k:
        raise RuntimeError("no API key (TYPESAFE_API_KEY or %s)" % KEY_FILE)
    return k


def ask_jev(state: dict, questions: Optional[dict] = None) -> dict:
    """One POST, one retry on 429/5xx/network. Raises on failure: a failed call
    is never read as an answer."""
    body = json.dumps({"model": Q.JEV_MODEL, "state": state,
                       "questions": questions or Q.build_questions()}).encode()
    req = urllib.request.Request(Q.API_URL, data=body, method="POST", headers={
        "Authorization": "Bearer " + api_key(), "Content-Type": "application/json"})
    err = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S, context=ssl_context()) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            err = "HTTP %d" % e.code
            if e.code != 429 and e.code < 500:
                break
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            err = type(e).__name__
        if attempt == 0:
            time.sleep(0.5)
    raise RuntimeError("Jev %s" % err)


# -------------------------------------------------------------- decide

def level(ans: dict) -> Tuple[int, bool]:
    """Lowest level covering COVER of the probability. (level, read_above_top)."""
    probs = {int(k): float(v) for k, v in ans["probabilities"].items()}
    top = max(probs, key=probs.get)
    total = 0.0
    for lv in sorted(probs):
        total += probs[lv]
        if total >= Q.COVER:
            return lv, lv > top
    return max(probs), max(probs) > top


def choice(answers: dict, name: str) -> Optional[str]:
    """The chosen option when it is clear (p >= YES), else None."""
    a = answers.get(name)
    if not a:
        return None
    c = a.get("choice")
    return c if float(a.get("probabilities", {}).get(c, 0)) >= Q.YES else None


def decide(answers: dict) -> Tuple[str, str, List[str]]:
    """The rows. Model first, then effort; the person's own words win."""
    why = []
    scope, _ = level(answers["scope"])
    diff, d_up = level(answers["difficulty"])
    delib, _ = level(answers["deliberation"])
    risk, _ = level(answers["risk"])
    care = choice(answers, "care")

    # model
    top = Q.MODELS.index(Q.TOP_BY_DIFFICULTY)
    named = choice(answers, "model_requested")
    if named in Q.MODELS:
        m = Q.MODELS.index(named)
        why.append("named model %s" % named)
    elif care == "best":
        m = Q.MODELS.index("fable")
        why.append("asks for the best work -> fable")
    else:
        m = min(diff, top)
        why.append("difficulty %d%s" % (diff, " (unsure, read up)" if d_up else ""))
        if scope == 3 and m < 2:
            m = 2; why.append("scope 3 -> opus")
        elif scope == 2 and m < 1:
            m = 1; why.append("scope 2 -> at least sonnet")
        if risk == 2 and m < 2:
            m = 2; why.append("cannot be undone -> opus")
        elif risk == 1:
            m = min(max(m + 1, 1), 2); why.append("costly if wrong -> one up")
        sec = (answers.get("security") or {}).get("noul", 0) >= Q.YES
        if sec and m < 2:
            m = 2; why.append("security or privacy -> opus")
        # fable: abstract or open (no settled goal) and at least analytical. A problem
        # that is only hard, long or risky stays on opus.
        # Difficulty is read at its most likely level here, not the 70% one: reading
        # up guards against an under-powered model, and opus is not that.
        dp = {int(k): float(v) for k, v in answers["difficulty"]["probabilities"].items()}
        if (answers.get("open_problem") or {}).get("noul", 0) >= Q.YES and max(dp, key=dp.get) >= 2:
            m = Q.MODELS.index("fable"); why.append("open problem, analytical or harder -> fable")
        if care == "quick" and risk == 0 and not sec and m > 1:
            m = 1; why.append("asks for quick -> sonnet")

    # effort
    named_e = choice(answers, "effort_requested")
    if named_e in Q.EFFORTS:
        e = Q.EFFORTS.index(named_e)
        why.append("named effort %s" % named_e)
    elif care == "best":
        e = 2
    else:
        e = delib
        if risk == 2:
            e = 2; why.append("cannot be undone -> high effort")
        elif risk == 1 and e < 1:
            e = 1
        if care == "quick" and risk == 0:
            e = 0; why.append("asks for quick -> low effort")
    if Q.MODELS[m] == "fable":
        # User's rule (2026-12-10): fable runs above medium only when the person names
        # both Fable and the effort ("fable, high effort"). A named high effort without
        # Fable, "best" and care words (嚴格, 仔細, 深入思考) keep fable at medium. A named
        # low or medium effort still wins. A session the person set to fable / high
        # gets no line for fable / medium, so it keeps its own effort.
        if named_e == "high" and named == "fable":
            return "fable", "high", why
        if named_e in Q.EFFORTS and Q.EFFORTS.index(named_e) <= Q.EFFORTS.index(Q.FABLE_EFFORT):
            return "fable", named_e, why
        if named_e == "high":
            why[-1] = "high effort named without naming fable -> fable stays medium"
        return "fable", Q.FABLE_EFFORT, why
    return Q.MODELS[m], Q.EFFORTS[e], why


def expected_work(answers: dict) -> Tuple[float, float]:
    """Expected (output tokens, requests) from the work_volume distribution."""
    a = answers.get("work_volume")
    if not a:
        return Q.WORK[1]
    out = steps = 0.0
    for k, p in a["probabilities"].items():
        o, n = Q.WORK[min(int(k), len(Q.WORK) - 1)]
        out += float(p) * o
        steps += float(p) * n
    return out, max(steps, 1.0)


def cost_in_place(model: str, ctx: int, out: float, steps: float) -> float:
    i, o, cw, cr = Q.PRICES[model]
    tok = steps * ctx * cr + steps * Q.NEW_TOKENS_PER_STEP * cw + out * o
    return tok / 1e6


def cost_delegate(main: str, sub: str, ctx: int, out: float, steps: float) -> float:
    mi, mo, mcw, mcr = Q.PRICES[main]
    si, so, scw, scr = Q.PRICES[sub]
    main_cost = Q.RELAY_REQUESTS * ctx * mcr + Q.BRIEF_TOKENS * mo + out * mcw
    sub_cost = (Q.SUBAGENT_FIXED * scw + (steps - 1) * Q.SUBAGENT_FIXED * scr
                + steps * Q.NEW_TOKENS_PER_STEP * scw + out * so)
    return (main_cost + sub_cost) / 1e6


def plan(r: dict, current: str, ctx: Optional[int]) -> dict:
    """Where the work runs. A stronger verdict always gets its model; a cheaper
    one is delegated only when that is actually cheaper and the work does not
    need this session."""
    model, effort = r["model"], r["effort"]
    ctx = ctx or Q.DEFAULT_CONTEXT
    needs = (r["answers"].get("needs_this_session") or {}).get("noul", 0) >= Q.YES
    out, steps = expected_work(r["answers"])
    p = {"verdict": (model, effort), "ctx": ctx, "needs_session": needs}
    idx = Q.MODELS.index
    # Work done here in a fable session runs at most at medium unless the person named
    # both Fable and high effort (user's rule, 2026-12-10). Medium injects nothing, so a
    # session the person set to fable / high keeps its own effort.
    both_named = (choice(r["answers"], "model_requested") == "fable"
                  and choice(r["answers"], "effort_requested") == "high")
    if current == "fable" and not both_named:
        e_cap = Q.EFFORTS.index(Q.FABLE_EFFORT)
        effort = Q.EFFORTS[min(Q.EFFORTS.index(effort), e_cap)]
    if model == current:
        p.update(mode="in_place", model=current, effort=effort, why="same model")
    elif Q.MODELS.index(model) > Q.MODELS.index(current):
        if needs:
            # Includes fable for an open problem that leans on this conversation: measured
            # 2026-12-03, opus high here (it has the conversation) beat a fable subagent reading
            # Jev-picked context 5:3 at about 1/7 the cost, so it stays (user chose this, 2026-12-04).
            # context.py (carry_context) is kept but no longer reached.
            p.update(mode="in_place", model=current, effort="high",
                     why="stronger model advised, but the work needs this session")
        else:
            p.update(mode="delegate", model=model, effort=effort, why="stronger model")
    elif needs:
        p.update(mode="in_place", model=current, effort=effort, why="needs this session")
    else:
        stay = cost_in_place(current, ctx, out, steps)
        go = cost_delegate(current, model, ctx, out, steps)
        p.update(cost_stay=round(stay, 4), cost_delegate=round(go, 4))
        if stay > go:
            effort = r["effort"]             # the subagent runs at the verdict's own effort
        if stay <= go:
            p.update(mode="in_place", model=current, effort=effort,
                     why="staying is cheaper ($%.3f vs $%.3f)" % (stay, go))
        else:
            p.update(mode="delegate", model=model, effort=effort,
                     why="delegating is cheaper ($%.3f vs $%.3f)" % (go, stay))
    return p


def route(request: str, recent: List[str] = (), last_reply: str = "",
          cwd: Optional[str] = None) -> dict:
    state = build_state(request, recent, last_reply, cwd)
    t0 = time.time()
    resp = ask_jev(state)
    model, effort, why = decide(resp["answers"])
    return {"model": model, "effort": effort, "reasons": why,
            "ambiguous": (resp["answers"].get("ambiguity") or {}).get("noul", 0) >= Q.YES,
            "risk": level(resp["answers"]["risk"])[0],
            "answers": resp["answers"], "usage": resp.get("usage"),
            "latency_ms": int((time.time() - t0) * 1000), "state": state}


def compact(answers: dict) -> str:
    out = []
    for k, a in answers.items():
        if a["type"] == "score":
            out.append("%s=%.1f" % (k, a["score"]))
        elif a["type"] == "noul":
            out.append("%s=%.2f" % (k, a["noul"]))
        else:
            out.append("%s=%s" % (k, a["choice"]))
    return " ".join(out)


# ---------------------------------------------------------------- hook

AUTOMATED = ("[SYSTEM NOTIFICATION", "<task-notification>", "<agent-message",
             "[Subagent hand-back]", "<system-reminder")


def is_off() -> bool:
    return os.environ.get("MODEL_AUTO_SWITCH", "").lower() in ("off", "0", "false") \
        or os.path.exists(OFF_PATH)


def log(entry: dict) -> None:
    os.makedirs(HOME_DIR, exist_ok=True)
    with open(LOG_PATH, "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def session_model(transcript_model: Optional[str]) -> str:
    """The family of the session's model: the last main-chain reply's model,
    else the default."""
    m = (transcript_model or "").lower()
    for fam in Q.MODELS:
        if fam in m:
            return fam
    return Q.DEFAULT[0]


def hook() -> int:
    data = json.load(sys.stdin)
    prompt = (data.get("prompt") or "").strip()
    if is_off() or not prompt or prompt.startswith("/") or any(m in prompt[:400] for m in AUTOMATED):
        return 0
    prompts, reply, t_model = read_transcript(data.get("transcript_path"))
    current = session_model(t_model)
    entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "session": data.get("session_id"),
             "prompt": prompt[:300], "session_model": current}
    try:
        r = route(prompt, prompts, reply, data.get("cwd"))
    except Exception as e:  # no verdict is never a cheaper model
        entry["error"] = str(e)[:200]
        log(entry)
        print(json.dumps({"systemMessage": "Jev: 無判斷（%s），維持 %s / %s" % (str(e)[:80], current, Q.DEFAULT[1])},
                         ensure_ascii=False))
        return 0
    ctx = session_context(data.get("transcript_path"))
    p = plan(r, current, ctx)
    model, effort = p["model"], p["effort"]
    tag = "jev-%s-%s" % (model, effort)
    entry.update({"route": tag, "verdict": "%s-%s" % p["verdict"], "mode": p["mode"],
                  "why": p["why"], "ctx": p["ctx"], "answers": compact(r["answers"]),
                  "reasons": r["reasons"], "latency_ms": r["latency_ms"],
                  "input_tokens": (r.get("usage") or {}).get("input_tokens")})
    log(entry)

    lines = []
    if p["mode"] == "delegate" and p.get("carry_context"):
        info = ex = None
        try:    # Jev picks, from the whole session, the turns that bear on this request
            info = CTX.build(data.get("transcript_path"), prompt, data.get("session_id"),
                             ask_jev, redact, os.path.join(HOME_DIR, "context"))
        except Exception as e:
            entry["context_error"] = str(e)[:120]
        if info:
            entry["context"] = {k: v for k, v in info.items() if k != "paths"}
            log(entry)
            carry = ("Jev picked, from this whole session, the %d turns that bear on the request "
                     "and saved them word for word (%d characters%s) in: %s. Tell it to read "
                     "%s first%s, to treat what the person said there as settled, and that "
                     "later turns override earlier ones. Your brief adds the request verbatim "
                     "and only what those files cannot hold: the state of the work right now, "
                     "file paths to look at, what a picture in this message shows, answer "
                     "language." % (info["turns"], info["chars"],
                                    ", %d pictures beside them" % info["images"] if info["images"] else "",
                                    ", ".join(info["paths"]),
                                    "all of them" if len(info["paths"]) > 1 else "it",
                                    " and to open the pictures they list" if info["images"] else ""))
        else:
            try:
                ex = write_excerpt(data.get("transcript_path"), data.get("session_id"), prompt)
            except Exception:
                ex = None
        if info:
            pass
        elif ex:
            carry = ("The recent conversation is saved word for word at %s: tell it to read "
                     "that file first and to treat what the person said there as settled. "
                     "Your brief adds the request verbatim and what the file cannot show: "
                     "what images or screens showed, the current state of the work, file "
                     "paths, standing rules, anything from before the file starts, answer "
                     "language." % ex)
        else:
            carry = ("It sees nothing of this conversation, so the brief must carry all of it "
                     "that bears on the request: the request verbatim, the person's own "
                     "earlier words on the subject (quoted), what was decided, tried and "
                     "rejected, standing rules and constraints, the current state, file "
                     "paths, answer language.")
        lines.append("%s: delegate this request to a subagent: Agent(subagent_type "
                     "general-purpose, model %s, effort %s). %s Tell it to list any question "
                     "only the person can answer instead of guessing. Relay its reply as is, "
                     "with those questions; when the person answers, continue the same "
                     "subagent with SendMessage instead of starting a new one."
                     % (tag, model, effort, carry))
    elif p["mode"] == "delegate":
        lines.append("%s: delegate this request to a subagent: Agent(subagent_type "
                     "general-purpose, model %s, effort %s) with a self-contained brief (the "
                     "request verbatim, answer language, paths, constraints, what this "
                     "conversation already settled); relay its reply as is." % (tag, model, effort))
    elif effort != Q.DEFAULT[1]:
        lines.append("%s: as your very first action, before thinking about the task, invoke "
                     "skill %sjev-effort-%s (it sets this turn's effort); then do the work "
                     "yourself." % (tag, os.environ.get("JEV_SKILL_PREFIX", ""), effort))
    if lines and r["risk"] == 2:
        lines.append("Ask the user before any step that cannot be undone.")
    if lines and r["ambiguous"]:
        lines.append("Jev finds the request unclear: if you agree, ask before working.")
    out = {}
    if lines:  # nothing injected (the session carries on as it is) needs no message
        out["systemMessage"] = "Jev: %s / %s" % (model, effort)
        out["hookSpecificOutput"] = {"hookEventName": "UserPromptSubmit",
                                     "additionalContext": " ".join(lines)}
    if out:
        print(json.dumps(out, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------- main

def main(argv: List[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "--hook":
        return hook()
    if argv[0] in ("on", "off"):
        os.makedirs(HOME_DIR, exist_ok=True)
        if argv[0] == "off":
            open(OFF_PATH, "w").close()
        elif os.path.exists(OFF_PATH):
            os.remove(OFF_PATH)
        print("model-auto-switch: %s" % argv[0])
        return 0
    if argv[0] == "status":
        print("hook: %s; log: %s" % ("off" if is_off() else "on", LOG_PATH))
        return 0
    words = [a for a in argv if not a.startswith("--")]
    r = route(" ".join(words), cwd=os.getcwd())
    if "--json" in argv:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print("jev-%s-%s" % (r["model"], r["effort"]))
        if "--explain" in argv:
            print("  " + "; ".join(r["reasons"]))
            print("  " + compact(r["answers"]))
            print("  %s input tokens, %d ms" % ((r.get("usage") or {}).get("input_tokens"), r["latency_ms"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
