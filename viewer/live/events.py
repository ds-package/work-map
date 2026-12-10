"""Validation shared by both record formats."""
from datetime import datetime
import json
from pathlib import Path
import re


def object_or_empty(value):
    return value if isinstance(value, dict) else {}


def array(value):
    return value if isinstance(value, list) else []


def record(line):
    try:
        return object_or_empty(json.loads(line))
    except (ValueError, RecursionError):
        return {}


def time_of(value):
    if not isinstance(value, str):
        return None
    match = re.fullmatch(
        r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?(Z|[+-][0-9]{2}:[0-9]{2})",
        value,
    )
    if match is None:
        return None
    seconds, fraction, zone = match.groups()
    microseconds = (fraction or "").ljust(6, "0")[:6]
    try:
        return datetime.fromisoformat(f"{seconds}.{microseconds}{zone.replace('Z', '+00:00')}").timestamp()
    except ValueError:
        return None


def path_value(value):
    return isinstance(value, str) and bool(value) and not any(
        ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value
    )


def is_file(path, root):
    if not path_value(path):
        return False
    try:
        return (root / path if root is not None else Path(path)).is_file()
    except OSError:
        return False
