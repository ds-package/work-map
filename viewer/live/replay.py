"""세션 기록 하나에서 지도 파일에 닿은 사건만 뽑아 정적 페이지가 재생할 데이터로 만든다.
담는 것: 시각(초), 동작(읽기·고치기 등), 지도 칸 번호, 에이전트 종류와 기록 파일에서 만든 짧은 별칭. 대화·명령 원문과 지도 밖 파일 이름은 담지 않는다."""
import bisect
from datetime import datetime, timezone
import hashlib
import os
import re
from pathlib import Path
import subprocess
import time

from .events import array, object_or_empty, record as parse_row, time_of
from .sources import ADAPTERS, metadata

# 재생에 넣는 동작. 도구의 실행(cmd)은 대상 경로가 없어 걸러지고 commands()가 낱말로 경로를 찾는다. 실패는 닿지 않았으므로 뺀다
KEEP = {"read", "edit", "add", "del", "skill", "cmd"}
WORDS = re.compile(r"[\s;&|<>()'\"`=]+")
LIMIT = 600
# 겹침을 세는 구간 길이와 한 타임라인에 합치는 세션 수(보드의 에이전트 색 5개)
WINDOW = 45 * 60
AGENTS = 5


def root_of(path, roots, bases):
    """파일이 속한 레포 뿌리. Orca 작업 공간은 지워져도 경로 규칙(<base>/<이름>)으로 찾는다."""
    hit = max((r for r in roots if r in path.parents), key=lambda r: len(r.parts), default=None)
    if hit is not None:
        return hit
    return next((base / path.relative_to(base).parts[0] for base in bases if base in path.parents), None)


def tracked(root):
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, timeout=10).stdout
        return set(os.fsdecode(out).split("\0"))
    except (OSError, subprocess.SubprocessError):
        return set()


def transcripts(homes):
    """모든 프로젝트의 기록. 다른 폴더에서 돈 세션도 레포 파일을 읽으므로 작업 폴더로 거르지 않는다."""
    claude = homes["claude"] / "projects"
    for path in [*claude.glob("*/*.jsonl"), *claude.glob("*/*/subagents/agent-*.jsonl")]:
        yield "claude", path
    for path in (homes["codex"] / "sessions").glob("*/*/*/rollout-*.jsonl"):
        yield "codex", path


# 이 글자가 없는 줄은 도구 호출·결과가 아니라 어차피 버려진다. 큰 기록을 빨리 읽으려고 먼저 거른다
NEEDLES = (b'"tool_use"', b'"tool_result"', b"item_completed", b'"session_meta"')


def commands(lines):
    """Claude가 명령(cat, sed, git 등)으로 다룬 파일. 명령 글을 낱말로 나눠 경로처럼 생긴 낱말만 '실행' 움직임으로 돌려준다.
    candidates가 읽기와 같은 규칙(작업 폴더 기준으로 풀어 레포 안 지도 파일인지)으로 거른다. 명령 글 자체는 담지 않는다"""
    out = []
    for line in lines:
        row = parse_row(line)
        if row.get("type") != "assistant":
            continue
        for block in map(object_or_empty, array(object_or_empty(row.get("message")).get("content"))):
            command = object_or_empty(block.get("input")).get("command") if block.get("name") == "Bash" else None
            if isinstance(command, str):
                out += [dict(at=row.get("timestamp"), op="cmd", path=word) for word in dict.fromkeys(WORDS.split(command))
                        if "." in word and len(word) < 512]
    return out


def candidates(files, roots, bases, homes, since):
    """기록 파일마다 지도에 닿은 사건 목록. (종류, 별칭, 사건[(시각, 동작, 칸)], 작업 공간 이름)"""
    index = {f["file"]: i for i, f in enumerate(files)}
    known = {}
    for kind, path in transcripts(homes):
        _, cwd_of, parse = ADAPTERS[kind]
        try:
            if path.stat().st_mtime < since:
                continue
            cwd, _ = metadata(path, cwd_of)
            lines = [line for line in path.read_bytes().split(b"\n") if any(n in line for n in NEEDLES)]
        except OSError:
            continue
        cwd = cwd if cwd is not None and cwd.is_absolute() else None
        moves, _ = parse(lines, pending={}, root=None, transcript_cwd=cwd)
        if kind == "claude":
            moves += commands(lines)
        events = []
        for move in moves:
            at, op, target = time_of(move["at"]), move["op"], move["path"]
            if at is None or at < since or op not in KEEP or not target:
                continue
            if target.startswith("skill:"):
                # 스킬 칸이 없는 지도는 그 스킬의 SKILL.md 칸으로 받는다(Claude는 스킬을 파일 읽기 없이 부른다)
                node = index.get(target, next((i for name, i in index.items()
                                               if name.endswith("/" + target[6:] + "/SKILL.md")), None))
            else:
                try:
                    absolute = (cwd / target if cwd else Path(target)).resolve()
                except (OSError, RuntimeError):
                    continue
                root = root_of(absolute, roots, bases) if absolute.is_absolute() else None
                if root is None:
                    continue
                name = absolute.relative_to(root).as_posix()
                node = index.get(name)
                if op == "add" and name in known.setdefault(root, tracked(root)):
                    op = "edit"
            if node is not None:
                events.append((at, op, node))
        if events:
            # 이름표에 붙일 작업 공간 이름: 지도 레포나 그 Orca 작업 공간일 때만. 그 밖의 작업 폴더 이름(고객사·개인 폴더일 수 있다)은 담지 않는다
            place = (cwd if cwd in roots else root_of(cwd, roots, bases)) if cwd else None
            yield kind, hashlib.sha256(os.fsencode(path)).hexdigest()[:6], sorted(events), place.name if place else ""


def record(repo, files, roots=(), homes=None, days=7, now=None):
    """최근 days일 기록에서 지도에 닿은 세션이 가장 많이 겹친 WINDOW초 구간 하나를 골라, 그 구간의 세션들을 한 타임라인으로 합친다.
    겹친 세션 수가 같으면 사건이 많은 구간, 그다음 최근 구간. 세션은 사건이 많은 순으로 AGENTS개까지. 없으면 None."""
    repo = Path(repo).resolve()
    homes = homes or {"claude": Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"),
                      "codex": Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")}
    roots = list(dict.fromkeys([repo, *(Path(r).resolve() for r in roots)]))
    bases = [Path.home() / "orca/workspaces" / repo.name]
    now = now or time.time()
    found = list(candidates(files, roots, bases, homes, now - days * 86400))
    if not found:
        return None
    times = [[at for at, _, _ in c[2]] for c in found]

    def inside(begin):
        return [(i, bisect.bisect_left(t, begin), bisect.bisect_right(t, begin + WINDOW)) for i, t in enumerate(times)]

    def score(begin):
        spans = [hi - lo for _, lo, hi in inside(begin) if hi > lo]
        return len(spans), sum(spans), begin

    begin = max((at for t in times for at in t), key=score)
    picked = sorted(((i, lo, hi) for i, lo, hi in inside(begin) if hi > lo), key=lambda x: x[1] - x[2])[:AGENTS]
    merged = sorted((at, op, node, k) for k, (i, lo, hi) in enumerate(picked) for at, op, node in found[i][2][lo:hi])[:LIMIT]
    # LIMIT에서 잘린 뒤 남은 사건으로 세션 수와 개수를 다시 센다(사건이 하나도 안 남은 세션은 뺀다)
    kept = sorted({k for *_, k in merged})
    renumber = {k: n for n, k in enumerate(kept)}
    agents = [dict(agent=found[picked[k][0]][0], who=found[picked[k][0]][1], place=found[picked[k][0]][3],
                   count=sum(1 for *_, j in merged if j == k)) for k in kept]
    merged = [(at, op, node, renumber[k]) for at, op, node, k in merged]
    first = merged[0][0]
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")
    return dict(agents=agents, start=iso(first), end=iso(merged[-1][0]), count=len(merged),
                moves=[[round(at - first, 1), op, node, k] for at, op, node, k in merged])
