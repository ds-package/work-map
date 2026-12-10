"""Locate each provider's transcripts and read its bounded connection metadata."""
from pathlib import Path
import re

from .claude import claude_moves
from .codex import codex_moves
from .events import array, object_or_empty, path_value, record

MARKER = re.compile(r"\borca_session_id:[\w-]+", re.ASCII | re.I)
OWN_MARKER = re.compile(r"^Your Orca session ID is:\s*(" + MARKER.pattern + ")", re.M | re.I)
# Codex는 첫 줄에 긴 지시문(150KB 넘게)을 넣고, AGENTS.md·환경 안내를 user 메시지로 먼저 붙인다
HEAD = 1024 * 1024
INJECTED = ("# AGENTS.md instructions", "<environment_context>", "<user_instructions>")


def claude_projects(directory, roots):
    prefixes = tuple(re.sub(r"[^A-Za-z0-9]", "-", str(root)) for root in roots)
    for project in directory.glob("projects/*"):
        if any(project.name == prefix or project.name.startswith(prefix + "-") for prefix in prefixes):
            for parent in project.glob("*.jsonl"):
                yield parent, parent
                for child in (project / parent.stem / "subagents").glob("agent-*.jsonl"):
                    yield child, parent


def codex_sessions(directory, roots):
    return ((path, path) for path in directory.glob("sessions/*/*/*/rollout-*.jsonl"))


def claude_cwd(row):
    return row.get("cwd")


def codex_cwd(row):
    if row.get("type") == "session_meta":
        return object_or_empty(row.get("payload")).get("cwd")


# 각 기록이 놓이는 폴더. 있는데 열 수 없으면(권한) 기록 없음과 구별한다
FOLDERS = {"claude": "projects", "codex": "sessions"}

ADAPTERS = {
    "claude": (claude_projects, claude_cwd, claude_moves),
    "codex": (codex_sessions, codex_cwd, codex_moves),
}


def user_text(row):
    if row.get("type") == "user":
        content = object_or_empty(row.get("message")).get("content")
    else:
        payload = object_or_empty(row.get("payload"))
        item = object_or_empty(payload.get("item"))
        if payload.get("type") == "item_completed" and item.get("type") == "UserMessage":
            content = item.get("content")
        elif row.get("type") == "response_item" and payload.get("role") == "user":
            content = payload.get("content")
        else:
            return ""
    if isinstance(content, str):
        return content
    return "\n".join(block["text"] for block in map(object_or_empty, array(content))
                     if block.get("type") in ("text", "input_text") and isinstance(block.get("text"), str))


def metadata(path, cwd_of=lambda row: None):
    with path.open("rb") as stream:
        head = stream.read(HEAD)
    cwd, marker, first_user = None, None, False
    for line in head.split(b"\n"):
        row = record(line)
        if cwd is None and path_value(value := cwd_of(row)):
            cwd = Path(value)
        if not first_user and (prompt := user_text(row)) and not prompt.lstrip().startswith(INJECTED):
            first_user = True
            own = OWN_MARKER.search(prompt)
            matches = {value.lower() for value in MARKER.findall(prompt)}
            marker = own[1].lower() if own else next(iter(matches)) if len(matches) == 1 else None
        if cwd is not None and first_user:
            break
    return cwd, marker


def link_marker(path):
    return metadata(path)[1]
