#!/usr/bin/env python3
"""PreToolUse hook for experts that must not change files (researcher, reviewer).

Lets a Bash command through only when every part of it is a known read or
search command; with --tests, common test and typecheck runners are allowed
too. Anything else is blocked with exit code 2, and the reason goes back to
the expert. A command that passes is then run inside macOS sandbox-exec,
which refuses file writes outside the temp folders and tool caches, so even
code a test run executes cannot change the project.

Hook input (stdin): {"tool_name": "Bash", "tool_input": {"command": "..."}}
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys

READ_COMMANDS = {
    "cat", "head", "tail", "less", "wc", "ls", "tree", "pwd", "cd", "file", "stat", "du",
    "grep", "egrep", "fgrep", "rg", "find", "sed", "sort", "uniq", "cut", "tr", "diff", "cmp",
    "echo", "printf", "which", "basename", "dirname", "realpath", "jq", "true",
}
GIT_READ = {
    "log", "show", "diff", "status", "blame", "grep", "ls-files", "rev-parse",
    "shortlog", "describe", "cat-file",
}
# (command, first argument or None for any) pairs a reviewer may run.
TEST_RUNNERS = [
    ("npm", "test"), ("npx", "tsc"), ("node", "--test"), ("pytest", None),
    ("cargo", "test"), ("cargo", "check"), ("cargo", "clippy"), ("go", "test"), ("go", "vet"),
]
NPM_RUN_SCRIPTS = {"test", "typecheck", "lint", "check"}
FIND_WRITES = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}
HARMLESS_REDIRECTS = re.compile(r"\d?>&\d|&?\d?>\s*/dev/null(?![\w./-])")
# Options of allowed commands that write files or run other programs.
WRITE_OPTIONS = {
    "sort": ("-o", "--output"),
    "tree": ("-o",),
    "rg": ("--pre",),
    "git": ("--output", "-O", "--open-files-in-pager"),
}
# Options that make a test runner change files (fixes, snapshot updates).
RUNNER_WRITE_OPTIONS = ("--fix", "-u", "--update-snapshot", "--updateSnapshot", "--snapshot-update", "--write")
# sed commands that write a file or run a shell: w/W/e as a command, or a w/e flag on s///.
SED_WRITES = re.compile(r"(^|[;{}\n]|[0-9$/])\s*[wWe]\s+\S|s(.).*?\2.*?\2[gpiImM0-9]*[we]")


def judge_command(command: str, tests: bool) -> str | None:
    """None if the command only reads; otherwise the reason it is blocked."""
    if re.search(r"\$\(|`|<\(|>\(", command):
        return "command substitution is not allowed"
    command = HARMLESS_REDIRECTS.sub(" ", command)
    if ">" in command:
        return "writing to a file with > is not allowed"
    for part in re.split(r"&&|\|\||[;|&\n]", command):
        try:
            words = shlex.split(part)
        except ValueError:
            return f"cannot parse: {part.strip()}"
        while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words = words[1:]  # leading VAR=value
        if words:
            reason = judge_simple(words, tests)
            if reason:
                return reason
    return None


def judge_simple(words: list[str], tests: bool) -> str | None:
    name, args = words[0], words[1:]
    if tests and is_test_runner(name, args):
        if name == "npx" and "--noEmit" not in args:
            return "npx tsc without --noEmit writes .js files"
        if any(a.split("=")[0] in RUNNER_WRITE_OPTIONS for a in args):
            return "fix or snapshot-update options change files"
        return None
    if name != "git" and name not in READ_COMMANDS:
        return f"{name} is not on the read-only list"
    for option in WRITE_OPTIONS.get(name, ()):
        if any(a == option or a.startswith(option + "=") or (option == "-O" and a.startswith("-O")) for a in args):
            return f"{name} {option} writes files or runs another program"
    if name == "git":
        while args and args[0] in ("-C", "--no-pager"):
            args = args[2:] if args[0] == "-C" else args[1:]
        if not args:
            return "git without a subcommand is not allowed"
        if args[0] not in GIT_READ:
            return f"git {args[0]} is not a read-only git command"  # also catches -c config overrides
        return None
    if name == "uniq" and len([a for a in args if not a.startswith("-")]) > 1:
        return "uniq with an output file writes it"
    if name == "sed" and any(a.startswith("-i") or a.startswith("--in-place") for a in args):
        return "sed -i edits files"
    if name == "sed" and any(SED_WRITES.search(a) for a in args if not a.startswith("-")):
        return "sed w/e commands write files or run a shell"
    if name == "find" and FIND_WRITES.intersection(args):
        return "find with -delete/-exec can change files"
    return None


def is_test_runner(name: str, args: list[str]) -> bool:
    if name == "npm" and len(args) >= 2 and args[0] == "run":
        return args[1] in NPM_RUN_SCRIPTS
    if name in ("python3", "python") and args[:2] == ["-m", "pytest"]:
        return True
    return any(name == cmd and (first is None or (args and args[0] == first)) for cmd, first in TEST_RUNNERS)


# Writes stay possible only where tools put throwaway files.
WRITABLE = ["/private/tmp", "/private/var/folders", "/dev", "~/.npm", "~/Library/Caches"]


# Tools that would write build output or caches into the project write them to
# temp folders instead, so their tests still run (one Rust target dir per project).
BUILD_OUTPUT_TO_TEMP = (
    'export CARGO_TARGET_DIR="/private/tmp/read-only-cargo-target${PWD//\\//_}" '
    "PYTHONDONTWRITEBYTECODE=1 "
    'PYTEST_ADDOPTS="-p no:cacheprovider ${PYTEST_ADDOPTS:-}"; '
)


def sandboxed(command: str) -> str:
    """The command wrapped so that it cannot write files outside WRITABLE."""
    paths = " ".join(f'(subpath "{os.path.expanduser(p)}")' for p in WRITABLE)
    profile = f"(version 1)(allow default)(deny file-write*)(allow file-write* {paths})"
    return f"/usr/bin/sandbox-exec -p {shlex.quote(profile)} /bin/bash -c {shlex.quote(BUILD_OUTPUT_TO_TEMP + command)}"


def main() -> int:
    tests = "--tests" in sys.argv[1:]
    payload = json.load(sys.stdin)
    if payload.get("tool_name") != "Bash":
        return 0
    tool_input = payload.get("tool_input", {})
    reason = judge_command(tool_input.get("command", ""), tests)
    if reason is None:
        # Run it, but inside the sandbox. Only the command changes; the permission
        # decision stays with the session.
        updated = {**tool_input, "command": sandboxed(tool_input["command"])}
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": updated}}))
        return 0
    allowed = "read and search commands" + (" and test runners" if tests else "")
    print(f"Blocked: {reason}. This expert must not change files; only {allowed} are allowed.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
