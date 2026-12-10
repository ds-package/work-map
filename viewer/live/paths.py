"""Translate transcript paths to worktree paths and public map positions."""
from pathlib import Path
import re

PRIVATE_PATH = re.compile(r"secret|credential|private.key|password", re.I)
# 스킬 호출은 파일 대신 'skill:이름' 자리로 옮긴다. 플러그인 접두어(design:)는 떼고 짧은 이름만 남긴다
SKILL_NAME = re.compile(r"(?:[\w.-]{1,64}:)?([a-z0-9][\w.-]{0,63})", re.I)


def skill_place(name):
    match = SKILL_NAME.fullmatch(name) if isinstance(name, str) else None
    return "skill:" + match.group(1) if match else None


def relative_path(path, root):
    try:
        candidate = Path(path)
        absolute = (root / candidate).resolve()
        relative = absolute.relative_to(root).as_posix()
    except (ValueError, OSError, RuntimeError):
        return None
    return relative if relative != "." else None


def to_node(path, root, files):
    if path.startswith("skill:"):
        return {"node": files[path]} if path in files else {"outside": path}
    relative = relative_path(path, root)
    if relative is None:
        return None
    if relative in files:
        return {"node": files[relative]}
    # 지도에 없는 파일은 같은 폴더의 지도 파일 하나를 이웃으로 단다. 보드가 그 폴더 묶음에 표시한다
    folder = Path(relative).parent.as_posix()
    near = next((i for name, i in files.items() if Path(name).parent.as_posix() == folder), None)
    return {"outside": Path(relative).name} if near is None else {"outside": Path(relative).name, "near": near}
