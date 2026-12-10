"""Pair Claude tool results with their calls across incremental reads."""
from pathlib import Path
import time

from .events import array, is_file, object_or_empty, path_value, record, time_of

from .paths import relative_path, skill_place

OPERATIONS = {
    "Read": "read", "Edit": "edit", "MultiEdit": "edit", "NotebookEdit": "edit",
    "Write": "add", "Glob": "read", "Grep": "read", "Bash": "cmd", "Skill": "skill",
}
NON_MOVEMENT_ROWS = {
    "progress", "summary", "system", "file-history-snapshot", "queue-operation",
    "attachment", "custom-title", "last-prompt", "agent-name", "agent-color", "pr-link",
    "data-flow-records", "api-request", "api-request-blob", "api-request-shape", "session-owner",
    "atis-latch", "ai-title", "mode", "tools-used", "cost-state",
}


def claude_moves(lines, pending=None, *, root=None, is_tracked=lambda path: False,
                 now=None, transcript_cwd=None, **_):
    pending = {} if pending is None else pending
    now = time.monotonic() if now is None else now
    for key, (_, _, deadline) in list(pending.items()):
        if deadline <= now:
            del pending[key]
    moves, unknown = [], 0
    for line in lines:
        row = record(line)
        kind = row.get("type")
        if kind not in ("assistant", "user"):
            unknown += not isinstance(kind, str) or kind not in NON_MOVEMENT_ROWS
            continue
        at, session = row.get("timestamp"), row.get("sessionId")
        if time_of(at) is None or not isinstance(session, str):
            unknown += 1
            continue
        cwd = transcript_cwd or root
        if path_value(row.get("cwd")) and Path(row["cwd"]).is_absolute():
            cwd = Path(row["cwd"])
        message = object_or_empty(row.get("message"))
        unsupported = False
        for block in map(object_or_empty, array(message.get("content"))):
            if kind == "assistant" and block.get("type") == "tool_use":
                name, key = block.get("name"), block.get("id")
                if not isinstance(name, str):
                    unsupported = True
                    continue
                if name not in OPERATIONS:
                    continue
                if not isinstance(key, str):
                    unsupported = True
                    continue
                inputs = object_or_empty(block.get("input"))
                field = {"Grep": "path", "Glob": "path", "NotebookEdit": "notebook_path"}.get(name, "file_path")
                path = inputs.get(field, inputs.get("file_path"))
                if name in ("Grep", "Glob") and not is_file(path, cwd):
                    continue
                op = OPERATIONS[name]
                if op == "skill":
                    path = skill_place(inputs.get("skill"))
                    if path is None:
                        unsupported = True
                        continue
                elif op == "cmd":
                    path = None
                elif not path_value(path):
                    unsupported = True
                    continue
                elif root is not None:
                    path = relative_path((cwd or root) / path, root)
                    if path is None:
                        continue
                if name == "Write" and is_tracked(path):
                    op = "edit"
                pending[(session, key)] = op, path, now + 30
            elif kind == "user" and block.get("type") == "tool_result":
                key = block.get("tool_use_id")
                call = pending.pop((session, key), None) if isinstance(key, str) else None
                if call:
                    op, path, _ = call
                    if block.get("is_error", False) is not False:
                        op = "fail"
                    moves.append(dict(key=key, src="claude", at=at, op=op, path=path))
        unknown += unsupported
    return moves, unknown
