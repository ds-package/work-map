"""Use Codex structured completion events and their allowlisted fields."""
from pathlib import Path

from .events import array, is_file, object_or_empty, path_value, record, time_of

from .paths import relative_path, skill_place

OPERATIONS = {"add": "add", "update": "edit", "delete": "del"}
OTHER_ROWS = ("session_meta", "response_item", "turn_context", "event_msg", "token_usage_record", "world_state")
OTHER_ITEMS = (
    "AgentMessage", "Reasoning", "UserMessage", "McpToolCall", "DynamicToolCall",
    "ImageView", "Extension", "ContextCompaction", "Plan", "WebSearch",
)


def codex_moves(lines, *, root=None, offsets=(), transcript_cwd=None, **_):
    moves, unknown = [], 0
    for index, line in enumerate(lines):
        row = record(line)
        kind = row.get("type")
        if kind not in OTHER_ROWS:
            unknown += 1
            continue
        payload = object_or_empty(row.get("payload"))
        if kind != "event_msg" or payload.get("type") != "item_completed":
            continue
        item = object_or_empty(payload.get("item"))
        kind, at = item.get("type"), row.get("timestamp")
        if kind in OTHER_ITEMS:
            continue
        if time_of(at) is None:
            unknown += 1
            continue
        unsupported = False
        item_id = item.get("id")
        key = (item_id if isinstance(item_id, str) and item_id
               else offsets[index] if offsets else index)
        targets = {}
        if kind == "CommandExecution":
            base = transcript_cwd or root
            cwd = base
            if path_value(item.get("cwd")):
                location = Path(item["cwd"])
                if location.is_absolute():
                    cwd = location
                elif base is not None and (base / location).is_dir():
                    cwd = base / location
            code = item.get("exit_code")
            for command in map(object_or_empty, array(item.get("parsed_cmd"))):
                action, path = command.get("type"), command.get("path")
                if action in ("unknown", "list_files") or (action == "search" and path in (None, "")):
                    continue
                if action not in ("read", "search") or not path_value(path) or type(code) is not int:
                    unsupported = True
                    continue
                if action == "search" and not is_file(path, cwd):
                    continue
                if cwd is not None:
                    path = str(cwd / path)
                targets[path] = "read" if code == 0 else "fail"
                # Codex는 스킬을 SKILL.md를 읽어서 쓴다. 성공한 읽기만 그 스킬 호출로 센다
                skill = skill_place(Path(path).parent.name) if Path(path).name == "SKILL.md" and code == 0 else None
                if skill:
                    targets[skill] = "skill"
        elif kind == "FileChange":
            if item.get("status") != "completed":
                continue
            for path, change in object_or_empty(item.get("changes")).items():
                change = object_or_empty(change)
                action = change.get("type")
                if action not in tuple(OPERATIONS):
                    unsupported = True
                    continue
                target = change.get("move_path") or path
                if not path_value(target):
                    unsupported = True
                    continue
                targets[target] = OPERATIONS[action]
        else:
            unsupported = True
        for target, op in targets.items():
            path = (target if target.startswith("skill:") or root is None
                    else relative_path(target, root))
            if path is not None:
                moves.append(dict(key=(key, path, op), src="codex", at=at, op=op, path=path))
        unknown += unsupported
    return moves, unknown
