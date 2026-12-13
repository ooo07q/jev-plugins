"""Everything Jev is asked, and every threshold. route.py holds the plumbing
and the rows that turn answers into a model and an effort.

Design rules (TypeSafe agent skill, docs.typesafe.ai):
- Jev judges, code decides. No question asks which model suits the task; the
  two *_requested Choices only ask what the person themselves asked for.
- Score levels are concrete situations that stand on their own.
- State has named fields; questions refer to them in backticks.
"""

JEV_MODEL = "jev-latest"
API_URL = "https://api.typesafe.ai/v1/systemone"

MODELS = ["haiku", "sonnet", "opus", "fable"]  # cheapest first
EFFORTS = ["low", "medium", "high"]
DEFAULT = ("opus", "medium")                  # the user's default; also the no-verdict answer
# The rows never pick a model above this one by difficulty, risk or "best": fable has
# one row of its own (an open problem that also needs analytical thinking) and one
# effort. Measured 2026-12-03 on 8 hard cases x 3: fable high scored the same as fable
# medium (99.4) for 36% more output, so the rows only ever choose medium for it.
TOP_BY_DIFFICULTY = "opus"
FABLE_EFFORT = "medium"

# A Score answer reads as the lowest level covering this much of Jev's
# probability: settled answers read as their top level, unsure ones read
# higher. User's rule: when unsure, safety and accuracy over cost.
COVER = 0.7
# A Noul or Choice counts as "yes" from here.
YES = 0.7

# How much context goes into the state (characters). The user asked for the
# full request, long pastes included; the cap only guards against runaway input.
REQUEST_CHARS = 100_000
RECENT_REQUESTS = 2
RECENT_CHARS = 2_000
LAST_REPLY_CHARS = 1_500
PROJECT_CHARS = 1_500
MAX_FILES = 8
# The verbatim conversation file a fable subagent reads when the work leans on this session.
EXCERPT_TAIL_BYTES = 40_000_000   # how far back in the transcript to look
EXCERPT_CHARS = 40_000            # whole file; the newest turns are kept
EXCERPT_USER_CHARS = 6_000        # one message of the person's
EXCERPT_REPLY_CHARS = 4_000       # the end of one reply
EXCERPT_SUMMARY_CHARS = 20_000    # a compaction summary

# --- cost comparison: delegate to a cheaper model, or stay in this session? ---
# $ per million tokens (claude-api skill, cached 2026-10-06). Cache write is not in
# that table: Claude Code uses the 1-hour cache, assumed 2x input. Haiku cache read
# is not listed either: assumed 0.1x input like the others.
PRICES = {  # input, output, cache_write, cache_read
    "fable":  (8.00, 40.00, 16.00, 0.20),   # Fable 5.2, claude-api skill 2026-12-03
    "opus":   (4.00, 20.00, 8.00, 0.20),
    "sonnet": (2.00, 10.00, 4.00, 0.20),
    "haiku":  (0.10,  0.50, 0.20, 0.01),
}
# Measured 2026-11-14: a general-purpose subagent starts with ~37k tokens of
# system prompt and tools before any work.
SUBAGENT_FIXED = 37_000
# What one level of `work_volume` means in tokens: (output tokens, model requests).
WORK = [(500, 1), (2_000, 3), (8_000, 10), (30_000, 40)]
NEW_TOKENS_PER_STEP = 2_000     # tool results and new text read per request
BRIEF_TOKENS = 800              # the main session writes the brief...
RELAY_REQUESTS = 2              # ...in one request and relays the reply in another
DEFAULT_CONTEXT = 30_000        # session context when the transcript has no usage yet


def build_questions():
    return {
        "scope": {
            "type": "score",
            "instructions": (
                "How much work does `request` ask for? If it continues earlier work "
                "('continue', 'retry', 'the rest', 'do the same for…'), judge the work "
                "that remains, using `recent_requests` and `last_reply`. "
                "`mentioned_files` gives the size of files it names."),
            "criteria": [
                "One step, or an answer in a few sentences: run one command, read or "
                "list one file, rename one thing, fix a typo, define a term, answer yes "
                "or no, or confirm something already done.",
                "One contained piece of work: edit one function or one file, write a "
                "short script, note, email or translation, summarize one text, or "
                "answer a question that needs reading two or three files.",
                "Several steps with a clear finish line across several files, tools or "
                "sources: implement a feature with tests, refactor a module, debug with "
                "a known reproduction, turn one source into several updated pages, or "
                "write a structured report from given material.",
                "No clear finish line, or the approach must be invented first: design a "
                "system, rework an architecture, find a failure nobody has localized, "
                "research an open question across many sources, or run a long project.",
            ],
        },
        "difficulty": {
            "type": "score",
            "instructions": "How hard is the thinking `request` needs, apart from how much work it is?",
            "criteria": [
                "Mechanical: look up, copy, reformat, run, or follow an explicit "
                "instruction. A careful beginner gets it right.",
                "Routine: a competent practitioner gets it right the first time from "
                "standard know-how, such as a clear bug fix, a common API, a plain "
                "explanation, or an ordinary piece of writing.",
                "Analytical: tracing causes across several parts, weighing trade-offs, "
                "reading long or dense material closely, or writing whose argument must "
                "hold together. A competent practitioner may get it wrong at first.",
                "Expert: a subtle bug with no obvious cause, a proof, a security or "
                "concurrency analysis, a novel design, or writing where the quality of "
                "thought is the whole point. Even experts need several passes.",
            ],
        },
        "deliberation": {
            "type": "score",
            "instructions": "How much thinking before acting does `request` need from whoever does it?",
            "criteria": [
                "The answer or next step is obvious at once: carry out the instruction "
                "or reply from memory, with nothing to check or weigh.",
                "Some care: plan a few steps, check one or two details, or pick between "
                "a couple of obvious options before acting.",
                "Only comes out right after step-by-step reasoning: compare "
                "alternatives, follow a chain of causes, verify edge cases or an "
                "argument, or make every claim hold up.",
            ],
        },
        "risk": {
            "type": "score",
            "instructions": "What happens if carrying out `request` goes wrong?",
            "criteria": [
                "Nothing lasting: it stays in the chat or in files that are easy to "
                "redo or under version control, and a mistake shows at once: reading, "
                "answering, drafting, editing, running tests, a local commit.",
                "Costly but recoverable, or it might go unnoticed: overwriting or "
                "bulk-editing data without a fresh backup, changing configuration other "
                "things depend on, touching credentials, permissions or production "
                "settings, or giving facts or figures someone will act on.",
                "It cannot be taken back: sending an email or message to other people, "
                "posting or publishing, paying or ordering, pushing to a shared branch "
                "or force-pushing, deploying, or deleting something with no backup, "
                "however small the content.",
            ],
        },
        "care": {
            "type": "choice",
            "instructions": "What does `request` say about how quick or careful the work should be?",
            "criteria": {
                "quick": "The person asks for a quick look, a rough draft, a first guess, "
                         "a one-liner, or says not to spend much effort or tokens.",
                "unstated": "The person says nothing about speed, care, or how capable "
                            "a model should do it.",
                "best": "The person asks for the best, most thorough, strict or careful "
                        "work ('嚴格', '仔細', '徹底', '認真', '嚴謹'), the strongest model, or "
                        "to take all the time needed.",
            },
        },
        "model_requested": {
            "type": "choice",
            "instructions": "Does `request` name a Claude model to do this work?",
            "criteria": {
                "none": "No model is named to do the work, or a model name appears only "
                        "as the subject (its price, code that calls it, a question about it).",
                "haiku": "The person asks for Haiku to do this work.",
                "sonnet": "The person asks for Sonnet to do this work.",
                "opus": "The person asks for Opus to do this work.",
                "fable": "The person asks for Fable to do this work.",
            },
        },
        "effort_requested": {
            "type": "choice",
            "instructions": "Does `request` name an effort or thinking level for this work?",
            "criteria": {
                "none": "No effort or thinking level is named. Words about speed or "
                        "length alone ('quick', 'fast', 'briefly', '快速', '簡短') are not "
                        "an effort level. Words asking for care or rigour ('strict', "
                        "'careful', 'thorough', 'serious', 'rigorous', '嚴格', '仔細', "
                        "'徹底', '認真', '嚴謹') only ask for careful work; they name no "
                        "thinking level either, whatever verb follows them ('嚴格審查', "
                        "'仔細檢查', '認真想一下').",
                "low": "The person explicitly asks for low effort or to think less, in "
                       "those terms ('low effort', 'don't think much', '少想一點').",
                "medium": "The person asks for medium effort.",
                "high": "The person names a high amount of effort or thinking itself: "
                        "high or max effort, ultrathink, or to think deeply or longer before "
                        "answering ('high effort', '深入思考', '想久一點').",
            },
        },
        "security": {
            "type": "noul",
            "instructions": "Does `request` ask for a judgment or change that bears on "
                            "security or privacy?",
            "criteria": {
                "true": "It asks whether something is vulnerable, leaked, exposed or "
                        "attacked, or changes how authentication, permissions, "
                        "credentials, encryption or the protection of personal data work, "
                        "even as a quick yes or no.",
                "false": "Protection plays no part in the work. Ordinary writing, code or "
                         "data handling that merely contains names, emails, orders or an "
                         "API key read from the environment counts as false.",
            },
        },
        "needs_this_session": {
            "type": "noul",
            "instructions": "Can `request` only be carried out by the assistant already in "
                            "this conversation, rather than by a fresh helper given a short "
                            "written brief?",
            "criteria": {
                "true": "It continues, runs or steers work set up earlier in the "
                        "conversation (\"run the next tests\", \"apply what we agreed\", "
                        "\"fix it as discussed\"), depends on decisions or results that are "
                        "only in `recent_requests` / `last_reply` and earlier turns, or asks "
                        "the assistant to coordinate other helpers, change its own settings, "
                        "or check back with the person step by step.",
                "false": "Everything needed fits in `request` itself plus a few file paths: "
                         "a self-contained question, text to rewrite, code to fix, or data "
                         "to convert.",
            },
        },
        "work_volume": {
            "type": "score",
            "instructions": "How much output and how many tool steps will doing `request` take?",
            "criteria": [
                "A single reply of a few hundred words or less, with no tool use.",
                "A reply of one or two thousand words, or one to three tool steps "
                "(read a file, run a command, make one edit).",
                "Several thousand words, or four to fifteen tool steps: reading several "
                "files, several edits, running tests and fixing what fails.",
                "Long work: dozens of tool steps or files, many rounds of edits and checks, "
                "or output of tens of thousands of words.",
            ],
        },
        "open_problem": {
            "type": "noul",
            "instructions": "Is `request` an open problem: one where what a good result "
                            "is has to be worked out as part of the work?",
            "criteria": {
                "true": "The goal, or the standard a good answer is held to, is itself "
                        "unsettled: an abstract or conceptual question with no agreed "
                        "answer, a direction, strategy or design to find with neither a "
                        "specification nor named options given, or a vague "
                        "dissatisfaction to diagnose ('something feels wrong and I "
                        "can't say what').",
                "false": "A finished, correct result can be recognised when it is "
                         "reached, however hard or long the work: a failing test to fix, "
                         "a feature with stated behaviour, a stated claim to prove, a "
                         "text to write, rewrite or summarise to a given brief, a factual "
                         "question, a setting to change, a choice between named options "
                         "with their trade-offs weighed, or a comparison on given criteria.",
            },
        },
        "ambiguity": {
            "type": "noul",
            "instructions": "Is something the work cannot go ahead without missing from "
                            "`request`, `recent_requests` and `last_reply`?",
            "criteria": {
                "true": "Which file or target, what output, or which of two conflicting "
                        "instructions is meant cannot be told, or a decision only the "
                        "person can make is left open.",
                "false": "What to do is clear from `request` and its context, even if the "
                         "work is hard; small gaps have an obvious sensible default.",
            },
        },
    }
