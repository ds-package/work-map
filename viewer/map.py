"""Serve one curated, commit-pinned work-map. No repository files are served by path."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from urllib.parse import parse_qs

from live.connection import LiveLogs
from live.orchestra import board
from live.paths import PRIVATE_PATH

HERE = Path(__file__).resolve().parent
# 예제는 레포 루트 examples/에 있다. 비공개 레포(viewer가 4단 아래)와 공개판(1단 아래) 모두에서 찾는다
EXAMPLES = next((p / "examples" for p in HERE.parents if (p / "examples/preferences").is_dir()), HERE.parent / "examples")
LIMIT = 12


def run(*args):
    return subprocess.check_output(args, stderr=subprocess.DEVNULL, timeout=5)


def git(repo, *args):
    return run("git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", repo, *args)


class MapInputError(ValueError):
    """Only fixed validation messages and step numbers may reach the CLI."""


SOURCE_TYPES = {
    ".py", ".sh", ".swift", ".md", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".json",
    ".go", ".rs", ".c", ".cpp", ".java", ".rb", ".kt", ".yaml", ".yml", ".toml",
    ".css", ".scss", ".html", ".vue", ".svelte",
}


def read_step(repo, commit, step, number, has_next):
    def invalid(hint):
        return MapInputError(f"{number}단계 · {hint}")

    if not isinstance(step, dict):
        raise invalid("단계는 JSON 객체로 작성하세요")
    path = step.get("file")
    if not isinstance(path, str) or not re.fullmatch(r"[\w/ .-]+", path):
        raise invalid("file에 공개할 상대 소스 경로를 지정하세요")
    parts = path.split("/")
    # 점 폴더(.claude, .github)도 기준 커밋에 추적된 일반 파일이면 근거로 쓴다. 상대 이동, .git 내부, .env 계열만 막는다
    if (any(part in {"", ".", ".."} or part.lower() == ".git" or part.lower().startswith(".env") for part in parts)
            or Path(path).suffix.lower() not in SOURCE_TYPES
            or PRIVATE_PATH.search(path)):
        raise invalid("file의 상대 경로와 허용 확장자를 확인하세요")
    try:
        entry = git(repo, "ls-tree", "--full-tree", "-lz", commit, "--", path)
        fields = entry.partition(b"\t")[0].split()
        if len(fields) != 4 or fields[0] not in {b"100644", b"100755"} or fields[1] != b"blob":
            raise invalid("기준 커밋에 file이 일반 파일로 있는지 확인하세요")
        if int(fields[3]) > 2_000_000:
            raise invalid("file은 2 MB 이내여야 합니다")
        raw = git(repo, "cat-file", "blob", fields[2])
    except (OSError, subprocess.SubprocessError):
        raise invalid("기준 커밋에 file이 일반 파일로 있는지 확인하세요") from None
    try:
        if b"\0" in raw:
            raise invalid("file에 UTF-8 텍스트 소스를 지정하세요")
        source = raw.decode().removesuffix("\n").split("\n") if raw else []
    except UnicodeDecodeError:
        raise invalid("file에 UTF-8 텍스트 소스를 지정하세요") from None
    line = step.get("line")
    if type(line) is not int or not 1 <= line <= len(source):
        raise invalid("line에 기준 커밋의 파일 범위 안 줄 번호를 지정하세요")
    relation = step.get("next") if has_next else ""
    for field, value in (("label", step.get("label")), ("lane", step.get("lane")), ("next", relation)):
        if not isinstance(value, str) or len(value) > 64:
            raise invalid(f"{field}에 64자 이내의 문자열을 지정하세요")
    excerpt = source[line - 1].strip()
    if len(excerpt) > 500 or re.search(r"/(?:Users|home)/|[A-Za-z]:\\Users\\|-----BEGIN .*PRIVATE KEY", excerpt):
        raise invalid("공개할 수 있는 짧은 근거 줄을 선택하세요")
    node = dict(file=path, line=line, label=step["label"], lane=step["lane"], next=relation)
    return node, excerpt


def pinned(repo, commit, hint):
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise MapInputError(f"{hint}에 40자리 기준 커밋을 지정하세요")
    try:
        if git(repo, "cat-file", "-t", commit).strip() != b"commit":
            raise MapInputError(f"{hint}에 대상 레포의 커밋을 지정하세요")
    except (OSError, subprocess.SubprocessError):
        raise MapInputError(f"{hint}의 레포에 기준 커밋이 있는지 확인하세요") from None


def structure(repo, spec, sources=None):
    """sources: 이름 → 다른 레포 경로. 단계의 source가 그 이름이면 spec.sources[이름] 커밋에서 근거를 읽는다."""
    if not isinstance(spec, dict):
        raise MapInputError("지도 입력은 JSON 객체로 작성하세요")
    commit = spec.get("commit")
    pinned(repo, commit, "commit")
    sources, pins = sources or {}, spec.get("sources") or {}
    if not isinstance(pins, dict) or set(pins) - set(sources):
        raise MapInputError("sources의 레포를 --source 이름=경로로 함께 지정하세요")
    for name, other in pins.items():
        pinned(sources[name], other, f"sources.{name}")
    question = spec.get("question")
    if not isinstance(question, str) or not 1 <= len(question) <= 180:
        raise MapInputError("question에 질문을 1~180자로 요약하세요")
    whole = spec.get("view") == "a6"
    routes = spec.get("routes", [spec])
    if not isinstance(routes, list) or not 1 <= len(routes) <= 5:
        raise MapInputError("routes에 1~5개 진입점을 지정하세요")
    nodes, lines = [], []
    entries = []
    for route in routes:
        if not isinstance(route, dict):
            raise MapInputError("각 경로는 JSON 객체로 작성하세요")
        steps = route.get("steps")
        if not isinstance(steps, list) or not 1 <= len(steps) <= (64 if whole else LIMIT):
            raise MapInputError("전체 지도 근거는 1~64개입니다" if whole else "steps에 1~12개 단계를 지정하세요")
        if "routes" in spec:
            for key, limit in (("title", 64), ("question", 180)):
                if not isinstance(route.get(key), str) or not 1 <= len(route[key]) <= limit:
                    raise MapInputError("진입점의 title과 question을 확인하세요")
            entries.append(dict(title=route["title"], question=route["question"],
                                start=len(nodes), end=len(nodes) + len(steps)))
        for number, step in enumerate(steps, 1):
            source = step.get("source") if isinstance(step, dict) else None
            if source is not None and source not in pins:
                raise MapInputError(f"{number}단계 · source는 sources에 있는 이름이어야 합니다")
            node, excerpt = read_step(sources[source] if source else repo, pins[source] if source else commit,
                                      step, number, not whole and number < len(steps))
            if source:
                node["source"], node["commit"] = source, pins[source]
            nodes.append(node)
            lines.append(excerpt)
    graph = dict(commit=commit, question=question, nodes=nodes, entries=entries)
    if "copy" in spec:
        if not isinstance(spec["copy"], dict):
            raise MapInputError("copy는 객체여야 합니다")
        graph["copy"] = spec["copy"]
    if whole and isinstance(spec.get("map"), dict):
        graph["map"] = read_map(spec["map"], nodes)
    return graph, lines


def read_map(data, steps):
    """A whole map read left to right: input, pipeline stages, output."""
    def text(value, limit):
        return isinstance(value, str) and 1 <= len(value) <= limit

    def fail(hint):
        return MapInputError(f"map · {hint}")

    if not isinstance(data, dict) or not text(data.get("title"), 64) or not text(data.get("intro"), 300):
        raise fail("title(64자)과 intro(300자)를 지정하세요")
    lanes = data.get("columns")
    kinds = [lane[0] if isinstance(lane, list) else None for lane in lanes] if isinstance(lanes, list) else []
    if (not 2 <= len(kinds) <= 8 or kinds[0] != "input" or kinds[-1] != "output"
            or any(kind != "stage" for kind in kinds[1:-1])
            or not all(len(lane) in (3, 4) and all(text(v, 64) for v in lane[1:3])
                       and (len(lane) == 3 or text(lane[3], 200)) for lane in lanes)):
        raise fail("columns는 [종류, 이름, 설명, 자세한 설명(선택, 200자)]이고 input, stage 0~6개, output 순입니다")
    nodes, ids = data.get("nodes"), set()
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= 40:
        raise fail("nodes에 점 1~40개를 지정하세요")
    for node in nodes:
        if (not isinstance(node, list) or len(node) != 7 or not re.fullmatch(r"[A-Za-z]{1,8}", str(node[0]))
                or not all(type(v) is int and 0 <= v <= 9 for v in node[1:4]) or node[2] >= len(lanes)
                or not all(text(v, 64) for v in node[4:]) or node[0] in ids):
            raise fail("nodes는 [id, 단계, 레인, 줄, 이름, 설명, 폴더]입니다")
        ids.add(node[0])
    edges = data.get("edges")
    if not isinstance(edges, list) or not all(
            isinstance(e, str) and (m := re.fullmatch(r"(\w+)>(\w+)(?::(?:main|keep))?", e))
            and {m[1], m[2]} <= ids for e in edges):
        raise fail("edges는 'a>b' 또는 'a>b:main' 꼴이고 두 점이 nodes에 있어야 합니다")
    scenes = data.get("scenes", [])
    if not isinstance(scenes, list) or len(scenes) > 5 or not all(
            isinstance(s, dict) and text(s.get("title"), 64) and isinstance(s.get("ids"), list)
            and 2 <= len(s["ids"]) <= 12 and set(s["ids"]) <= ids for s in scenes):
        raise fail("scenes는 {title, ids} 0~5개입니다")
    if not all(set(step["label"].split(">")) <= ids for step in steps):
        raise fail("steps의 label에 nodes의 id를 쓰세요")
    return dict(title=data["title"], intro=data["intro"], columns=lanes, nodes=arrange(nodes, edges), edges=edges,
                scenes=[dict(title=s["title"], ids=s["ids"]) for s in scenes])


def arrange(nodes, edges, sweeps=4):
    """화면 순서: 칸과 폴더 묶음(처음 나온 자리)은 그대로 두고, 묶음 안 파일만 다른 칸 이웃의 평균 위치로 정렬해 선 엇갈림을 줄인다.
    돌려주는 점의 [1]은 칸 안 화면 순서, [3]은 0이다. 지도 JSON은 바꾸지 않는다."""
    columns = {}
    for node in sorted(nodes, key=lambda n: (n[1], n[3])):
        columns.setdefault(node[2], {}).setdefault(node[6], []).append(node[0])
    col = {n[0]: n[2] for n in nodes}
    near = {n[0]: set() for n in nodes}
    for edge in edges:
        a, b = edge.split(":")[0].split(">")
        if col[a] != col[b]:
            near[a].add(b)
            near[b].add(a)

    def positions():
        out = {}
        for groups in columns.values():
            order = [i for ids in groups.values() for i in ids]
            for k, i in enumerate(order):
                out[i] = k / max(1, len(order) - 1)
        return out

    links = [tuple(e.split(":")[0].split(">")) for e in edges]

    def tangles():
        # 화면 선 대신 (칸 번호, 칸 안 위치) 사이 곧은 선으로 엇갈림을 어림한다. 같은 칸 안 연결은 구간이 서로 물리면 하나로 센다
        pos, count = positions(), 0
        for k, (a, b) in enumerate(links):
            for c, d in links[k + 1:]:
                if len({a, b, c, d}) < 4:
                    continue
                if col[a] == col[b] == col[c] == col[d]:
                    (p, q), (r, t) = sorted((pos[a], pos[b])), sorted((pos[c], pos[d]))
                    count += p < r < q < t or r < p < t < q
                elif col[a] != col[b] and col[c] != col[d]:
                    P, Q, R, T = ((col[i], pos[i]) for i in (a, b, c, d))
                    side = lambda o, u, v: (u[0] - o[0]) * (v[1] - o[1]) - (u[1] - o[1]) * (v[0] - o[0])
                    count += side(P, Q, R) * side(P, Q, T) < 0 and side(R, T, P) * side(R, T, Q) < 0
        return count

    for sweep in range(sweeps):
        for c in sorted(columns, reverse=sweep % 2 == 1):
            pos = positions()
            for ids in columns[c].values():
                key = {i: sum(pos[j] for j in near[i]) / len(near[i]) if near[i] else pos[i] for i in ids}
                ids.sort(key=lambda i: key[i])
    # 평균 정렬 뒤 묶음 안 이웃 둘을 바꿔 어림 엇갈림이 줄면 남긴다
    best, better = tangles(), True
    while better:
        better = False
        for groups in columns.values():
            for ids in groups.values():
                for k in range(len(ids) - 1):
                    ids[k], ids[k + 1] = ids[k + 1], ids[k]
                    now = tangles()
                    if now < best:
                        best, better = now, True
                    else:
                        ids[k], ids[k + 1] = ids[k + 1], ids[k]
    rank = {i: k for groups in columns.values() for k, i in enumerate(i for ids in groups.values() for i in ids)}
    return sorted(([n[0], rank[n[0]], n[2], 0, *n[4:]] for n in nodes), key=lambda n: (n[2], n[1]))


def file_owners(steps):
    """근거 파일 → 지도 점. 점 하나만 단 근거(label이 id)가 먼저고, 없으면 그 파일이 처음 나온 관계선의 출발 점이다.
    --ask와 실시간 보기가 같은 규칙을 쓴다."""
    explicit, first = {}, {}
    for step in steps:
        if ">" not in step["label"]:
            explicit.setdefault(step["file"], step["label"])
        first.setdefault(step["file"], step["label"].split(">")[0])
    return {name: explicit.get(name, node) for name, node in first.items()}


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def common_dir(repo):
    return git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").rstrip()


def worktrees(repo):
    output = git(repo, "worktree", "list", "--porcelain", "-z")
    return [Path(os.fsdecode(v[9:])).resolve() for v in output.split(b"\0") if v.startswith(b"worktree ")]


def orca(*args):
    data = json.loads(run(os.environ.get("ORCA_CLI_COMMAND") or "orca", *args, "--environment", "local", "--json"))
    if not data.get("ok"):
        raise ValueError("Orca 조회 실패")
    return data["result"]


def sessions(paths):
    with ThreadPoolExecutor(max_workers=2) as pool:
        spaces_job = pool.submit(orca, "worktree", "ps")
        agents_job = pool.submit(orca, "agent", "list")
        spaces, agents = spaces_job.result(), agents_job.result()
    ids, names = {}, {}
    for space in spaces["worktrees"]:
        if space.get("hostId") != "local" or space.get("workspaceKind") != "git":
            continue
        path = Path(space["path"]).resolve()
        wid = space["worktreeId"]
        if path in paths and wid == f'{space["repoId"]}::{space["path"]}':
            ids[wid] = path
            name = space.get("displayName")
            if isinstance(name, str) and name.strip():
                names[path] = name
    groups = {p: [] for p in paths}
    for agent in agents["agents"]:
        path = ids.get(agent.get("worktreeId"))
        if path and agent.get("hostId") == "local" and agent.get("agent") in {"claude", "codex"}:
            state = agent.get("state")
            sid = agent.get("orcaSessionId", "")
            if not isinstance(sid, str) or not sid:
                continue
            alias = hashlib.sha256(sid.encode()).hexdigest()[:6]
            groups[path].append(dict(id=alias, sid=sid, paneKey=agent.get("paneKey"),
                                     agent=agent["agent"], state=state if state in
                                     {"working", "blocked", "waiting", "done"} else "unknown"))
    return groups, names, bool(spaces.get("truncated") or agents.get("truncated"))


# 메시지 종류만 보인다. 받는 쪽(dispatch·run 손잡이)은 세션으로 풀 수 없어 보낸 쪽만 잇는다
TALK = re.compile(r"^(?:orca_session_id:|structured-agent-session-)([0-9a-f-]{36})")


def talks(groups, now=None):
    aliases = {a["sid"].removeprefix("orca_session_id:"): a["id"]
               for agents in groups.values() for a in agents}
    since = (now or time.time()) - 120
    out = []
    for message in orca("orchestration", "inbox", "--limit", "30", "--full").get("messages") or []:
        sender = next((m.group(1) for key in ("from_handle", "sender_pane_key")
                       if isinstance(message.get(key), str) and (m := TALK.match(message[key]))), None)
        try:
            at = datetime.fromisoformat(message["created_at"].replace("Z", "+00:00")).timestamp()
        except (KeyError, AttributeError, ValueError):
            continue
        kind = message.get("type")
        if sender in aliases and at >= since and isinstance(kind, str) and len(kind) <= 32:
            out.append(dict(who=aliases[sender], type=kind, at=message["created_at"]))
    return out[:12]


def changes(path, nodes):
    raw = git(path, "status", "--porcelain=v1", "--no-renames", "-z", "-uall")
    files = {os.fsdecode(v[3:]) for v in raw.split(b"\0") if v}
    return dict(nodes=[i for i, n in enumerate(nodes) if n["file"] in files],
                outside=len(files - {n["file"] for n in nodes}))


ERRORS = (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError)


class Activity:
    def __init__(self, repo, nodes, *, homes=None):
        self.repo, self.nodes = repo, nodes
        self.common = common_dir(repo)
        self.last = {}
        self.cache = None
        self.until = 0
        self.lock = Lock()
        self.logs = LiveLogs(nodes, self.tracked, homes)
        # 봇·항목·워커 묶음은 Orca 호출이 많아(수 초) 따로 돌리고 마지막 결과를 붙인다
        self.bots, self.bots_job, self.bots_next = None, None, 0
        self.bots_pool = ThreadPoolExecutor(max_workers=1)

    def tracked(self, root):
        try:
            return set(os.fsdecode(git(root, "ls-files", "--cached", "-z")).split("\0"))
        except ERRORS:
            return set()

    def snapshot(self, after=0):
        with self.lock:
            data = self._snapshot()
            if after == 0:
                return data
            return dict(data, moves=[move for move in data["moves"] if move["seq"] > after])

    def _snapshot(self):
        if time.monotonic() < self.until:
            return self.cache
        if common_dir(self.repo) != self.common:
            raise ValueError("선택 레포가 변경됐습니다")
        roots = list(dict.fromkeys([self.repo, *worktrees(self.repo)]))
        paths = []
        partial = len(roots) > LIMIT
        for path in roots[:LIMIT]:
            try:
                if common_dir(path) == self.common:
                    paths.append(path)
                else:
                    partial = True
            except ERRORS:
                partial = True
        try:
            groups, names, truncated = sessions(paths)
            partial |= truncated
            self.last["orca"] = timestamp()
        except ERRORS:
            groups, names = None, {}
        try:
            said = talks(groups) if groups else []
        except ERRORS:
            said = []
        if self.bots_job and self.bots_job.done():
            try:
                self.bots = dict(self.bots_job.result(), at=timestamp())
            except Exception:  # 못 읽으면 지난 결과에 실패만 표시한다
                self.bots = dict(self.bots or {}, failed=True)
            self.bots_job = None
        if self.bots_job is None and groups is not None and time.monotonic() >= self.bots_next:
            self.bots_job = self.bots_pool.submit(board, orca, groups)
            self.bots_next = time.monotonic() + 8
        rows = []
        for path in paths:
            key = hashlib.sha256(os.fsencode(path)).hexdigest()[:8]
            head = None
            try:
                head = git(path, "rev-parse", "HEAD").decode().strip()
                diff = changes(path, self.nodes)
                self.last[key] = timestamp()
            except ERRORS:
                diff = None
            rows.append(dict(id=key, name=names.get(path), current=path == self.repo, head=head,
                             git=diff, gitAt=self.last.get(key),
                             agents=[{key: a[key] for key in ("id", "agent", "state")}
                                     for a in groups[path][:32]] if groups is not None else None))
            partial |= groups is not None and len(groups[path]) > 32
        self.cache = dict(rows=rows, orcaAt=self.last.get("orca"), partial=partial, talks=said, bots=self.bots,
                          **self.logs.scan(groups))
        self.until = time.monotonic() + 1.8
        return self.cache


class Replay:
    """공개 시연의 활동: 실제 Orca·Git·세션 기록을 읽지 않고 정해 둔 이동을 시계에 맞춰 되풀이한다."""

    def __init__(self, script, files, clock=time.time):
        index = {}
        for i, f in enumerate(files):
            index.setdefault(f["id"], i)
        self.agents = [dict(id=a["id"], agent=a["agent"], state="working") for a in script["agents"]]
        self.steps = [(t, who, index[node], op) for t, who, node, op in script["moves"]]
        self.period = self.steps[-1][0] + script.get("rest", 6)
        self.clock, self.start = clock, clock()

    def snapshot(self, after=0):
        now = self.clock()
        lap, within = divmod(now - self.start, self.period)
        iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")
        moves = [dict(who=who, at=iso(now - within + t), op=op, node=node, outside=None,
                      seq=int(lap) * len(self.steps) + i + 1)
                 for i, (t, who, node, op) in enumerate(self.steps) if t <= within]
        logs = {kind: dict(at=iso(now), unknown=0, skipped=0, state="ok") for kind in ("claude", "codex")}
        return dict(rows=[dict(id="demo", name="시연", current=True, head=None, git=dict(nodes=[], outside=0),
                               gitAt=iso(now), agents=self.agents)],
                    orcaAt=iso(now), partial=False, talks=[], unlinked=0, logs=logs, logAt=iso(now),
                    moves=[m for m in moves if m["seq"] > after])


def skill_files(graph, skills):
    """스킬 지도: 점마다 자기 근거 파일 한 칸, 스킬 점은 'skill:이름' 칸을 하나 더 둔다."""
    files = [dict(file=n["file"], id=n["label"], label=n["label"]) for n in graph["nodes"] if ">" not in n["label"]]
    ids = {f["id"] for f in files}
    if not isinstance(skills, dict) or not set(skills.values()) <= ids:
        raise MapInputError("skills에 스킬 이름과 지도 점 id를 짝지어 주세요")
    return files + [dict(file="skill:" + name, id=node, label=name) for name, node in skills.items()]


def attach_files(graph, spec, demo=False):
    """실시간 보기·재생이 가리키는 칸 목록(graph["files"])을 단다. 돌려주는 값: (스킬 지도인가, 전체 지도인가)"""
    # "map": "skills"는 지도 없이 스킬 파일만 잇는 옛 형식이다. 보드 없이 단계 목록 화면으로 열린다
    skills = spec.get("map") == "skills" or ("map" in graph and "skills" in spec)
    whole = spec.get("view") == "a6" and (skills or not demo)
    if skills:
        graph["files"] = skill_files(graph, spec.get("skills"))
    elif whole:
        graph["files"] = [dict(file=name, id=node, label=name) for name, node in file_owners(graph["nodes"]).items()]
    return skills, whole


def serve(repo, spec, port, sources=None, static=False, check=None):
    """static: 실시간 보기를 끄고 세션·Orca를 읽지 않는다. check: 서버를 띄운 뒤 주소로 부르고 그 종료 코드를 돌려준다."""
    graph, evidence = structure(repo, spec, sources)
    demo = spec.get("demo") is True
    graph["static"] = static
    skills, whole = attach_files(graph, spec, demo)
    if whole:
        graph["head"] = git(repo, "rev-parse", "HEAD").decode().strip()
        # 보드 머리의 레포 이름(owner/name). 원격이 없으면 폴더 이름
        try:
            remote = git(repo, "remote", "get-url", "origin").decode().strip()
        except (OSError, subprocess.SubprocessError):
            remote = ""
        slug = re.search(r"[:/]([\w.-]+/[\w.-]+?)(?:\.git)?$", remote)
        graph["repo"] = slug[1] if slug else Path(repo).resolve().name
    if demo and skills:
        # 시연은 이 뷰어와 함께 실린 예제 재생만 쓴다
        script = json.loads((EXAMPLES / "skill-stack/replay.json").read_text(encoding="utf-8"))
        activity = Replay(script, graph["files"])
    else:
        activity = None if demo or static else Activity(repo, graph.get("files", graph["nodes"]))
    prefix = "/" + secrets.token_urlsafe(18) + "/"
    assets = {}
    ui = {name: (mime, (HERE / filename).read_text()) for name, mime, filename in (
        ("", "text/html", "index.html"), ("map.css", "text/css", "map.css"),
        ("map.js", "application/javascript", "map.js"))}

    if whole and "map" in graph:
        # 인풋→아웃풋 지도는 칸 보드로 연다
        ui[""] = ("text/html", (HERE / "board.html").read_text())
        for name, mime in (("board.js", "application/javascript"), ("board.css", "text/css"),
                           ("linecheck.js", "application/javascript"),
                           ("universe.js", "application/javascript")):
            ui[name] = (mime, (HERE / name).read_text())
        for icon in (HERE / "icons").iterdir():
            ui["icons/" + icon.name] = ("image/png", icon.read_bytes()) if icon.suffix == ".png" \
                else ("image/svg+xml", icon.read_text())

    def add_route(path, data, lines):
        data["demo"] = demo
        for name, asset in ui.items():
            assets[path + name] = asset
        assets[path + "structure"] = ("application/json", json.dumps(data))
        for i, line in enumerate(lines):
            node = data["nodes"][i]
            assets[f"{path}evidence/{i}"] = ("text/plain", f'{node.get("commit", data["commit"])}\n{node["file"]}:{node["line"]}\n\n{line}')

    add_route("", graph, evidence)
    if demo and not skills:
        restore = spec.get("restore")
        if not isinstance(restore, dict):
            raise MapInputError("시연의 restore에 다시 열기 경로를 지정하세요")
        add_route("read/", *structure(repo, dict(restore, commit=graph["commit"])))
        # Only the example shipped with this viewer is executable in demo mode.
        example = EXAMPLES / "preferences"
        for name, mime in (("index.html", "text/html"), ("app.css", "text/css"),
                           ("storage.js", "application/javascript"), ("state.js", "application/javascript"),
                           ("screen.js", "application/javascript")):
            assets["app/" + ("" if name == "index.html" else name)] = (mime, (example / name).read_text())

    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *args):
            pass

        def do_GET(self):
            if (self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}"
                    or not self.path.startswith(prefix)
                    or self.headers.get("Sec-Fetch-Site") == "cross-site"):
                return self.send_error(403)
            route = self.path[len(prefix):]
            if demo and route == "app/?reopened":
                route = "app/"
            name, _, query = route.partition("?")
            if name == "activity" and activity is not None:
                values = parse_qs(query, keep_blank_values=True).get("after", ["0"])
                if len(values) != 1 or not re.fullmatch(r"[0-9]{1,19}", values[0]):
                    return self.send_error(400)
                try:
                    mime, body = "application/json", json.dumps(activity.snapshot(int(values[0])))
                except ERRORS:
                    return self.send_error(503)
            elif route in assets:
                mime, body = assets[route]
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime if isinstance(body, bytes) else mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' https://github.com https://avatars.githubusercontent.com; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            try:
                self.wfile.write(body if isinstance(body, bytes) else body.encode())
            except (BrokenPipeError, ConnectionResetError):
                pass

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        entry = "app/" if demo and not skills else ""
        url = f"http://127.0.0.1:{server.server_port}{prefix}{entry}"
        if check:
            Thread(target=server.serve_forever, daemon=True).start()
            return check(url)
        print(url, flush=True)
        server.serve_forever()


def column_title(columns, i):
    kind, name = columns[i][:2]
    return ("인풋" if kind == "input" else "아웃풋" if kind == "output" else f"{i}단계") + " · " + name


def ask(graph, lines, query, full=False):
    """Text answer for agents: the map's input, stages and output, or where one file sits and its evidence lines."""
    data = graph.get("map")
    if data is None:
        return "error: 이 지도 JSON에는 열 정보(map)가 없습니다. 인풋·단계·아웃풋 질의는 map이 있는 지도만 됩니다\n"
    columns, nodes = data["columns"], data["nodes"]
    names = {n[0]: n[4] for n in nodes}
    clip = (lambda text: text) if full else (lambda text: text if len(text) <= 80 else text[:79] + "…")
    if not query:
        stages = [c[1] for c in columns if c[0] == "stage"]
        count = lambda kind: sum(columns[n[2]][0] == kind for n in nodes)
        out = [f"map: {data['title']}",
               f"flow: 인풋 {count('input')}개 → 파이프라인 {len(stages)}단계({' → '.join(stages)}) → 아웃풋 {count('output')}개",
               f"columns[{len(columns)}]{{column,{'desc,' if full else ''}nodes}}:"]
        for i, column in enumerate(columns):
            members = " ".join(n[4] if not full else f"{n[4]}({n[5]})" for n in sorted(nodes, key=lambda n: n[1]) if n[2] == i)
            out.append(f"  {column_title(columns, i)},{column[2] + ',' if full else ''}{members}")
        out.append("help: --ask <파일 경로>로 파일 하나의 자리와 근거 줄을 봅니다" + ("" if full else ". --full은 열 설명과 점 설명까지"))
        return "\n".join(out) + "\n"
    owner = file_owners(graph["nodes"])
    hits = [f for f in owner if f == query] or [f for f in owner if f.endswith("/" + query)]
    ids = {owner[f] for f in hits} or {n[0] for n in nodes if n[4] == query or n[0] == query}
    if not ids:
        return f"file: {query}\nat: 지도에 없음\nhelp: --ask만 주면 지도에 있는 점 목록이 나옵니다\n"
    out = []
    order = lambda node: 1 + sorted((n for n in nodes if n[2] == node[2]), key=lambda n: (n[1], n[3])).index(node)
    for node in (n for n in nodes if n[0] in ids):
        files = sorted(f for f in hits if owner[f] == node[0]) or ["(레포 밖 점)"]
        out += [f"file: {files[0]}", f"at: {column_title(columns, node[2])} · {order(node)}번째 · {node[4]} ({node[5]})"]
        links = [(step, line) for step, line in zip(graph["nodes"], lines) if node[0] in step["label"].split(">")]
        out.append(f"evidence[{len(links)}]{{relation,at,line}}:")
        for step, line in links if full else links[:8]:
            a, _, b = step["label"].partition(">")
            relation = f"{names[a]} → {names[b]}" if b else "파일 근거"
            out.append(f"  {relation},{step['file']}:{step['line']},{clip(line)}")
        if not full and len(links) > 8:
            out.append(f"  … {len(links) - 8}개 더, --full로 모두")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("route", type=Path)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--source", action="append", default=[], metavar="이름=경로",
                        help="근거를 함께 읽을 다른 레포(예: docs=../docs)")
    parser.add_argument("--demo", action="store_true", help="스킬 지도를 예제 재생으로 연다(실제 활동을 읽지 않음)")
    parser.add_argument("--ask", nargs="?", const="", metavar="파일",
                        help="화면 없이 글로 답한다. 값 없이 쓰면 인풋·단계·아웃풋 요약, 파일 경로를 주면 그 파일의 자리와 근거 줄")
    parser.add_argument("--full", action="store_true", help="--ask·--check-lines 출력을 줄이지 않는다")
    parser.add_argument("--static", action="store_true",
                        help="실시간 보기 없이 연다. 세션 기록·Orca를 읽지 않는다(사내·남의 레포)")
    parser.add_argument("--check-lines", action="store_true",
                        help="헤드리스 Chrome 1440x900에서 보드 선의 겹침·엇갈림·글자 위 지나감·뭉침을 세고 기준을 넘으면 1로 끝난다")
    parser.add_argument("--shot", metavar="파일.png", help="--check-lines가 잰 화면을 PNG로 남긴다")
    args = parser.parse_args()
    try:
        try:
            root = Path(os.fsdecode(git(args.repo, "rev-parse", "--show-toplevel")).strip()).resolve()
        except (OSError, subprocess.SubprocessError):
            raise MapInputError("대상 레포 경로와 Git 실행 상태를 확인하세요") from None
        try:
            spec = json.loads(args.route.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            raise MapInputError("경로 JSON 파일의 위치와 UTF-8 JSON 문법을 확인하세요") from None
        if not 0 <= args.port <= 65535:
            raise MapInputError("포트 번호는 0~65535 사이로 지정하세요")
        if args.demo:
            spec = dict(spec, demo=True)
        sources = {}
        for value in args.source:
            name, _, location = value.partition("=")
            if not re.fullmatch(r"[a-z]{1,16}", name) or not location:
                raise MapInputError("--source는 이름=경로로 지정하세요")
            try:
                sources[name] = Path(os.fsdecode(git(Path(location).expanduser(), "rev-parse", "--show-toplevel")).strip()).resolve()
            except (OSError, subprocess.SubprocessError):
                raise MapInputError(f"--source {name}의 레포 경로를 확인하세요") from None
        if args.ask is not None:
            sys.stdout.write(ask(*structure(root, spec, sources), args.ask, args.full))
            raise SystemExit(0)
        if args.check_lines:
            def check(url):
                return subprocess.run(["node", str(HERE / "lines.mjs"), url, *(["--full"] if args.full else []),
                                       *(["--shot", args.shot] if args.shot else [])]).returncode
            raise SystemExit(serve(root, spec, args.port, sources, static=True, check=check))
        serve(root, spec, args.port, sources, static=args.static)
    except MapInputError as exc:
        parser.exit(1, f"{exc}\n")
    except ERRORS:
        parser.exit(1, "뷰어 파일, Git 접근 상태와 로컬 포트 사용 여부를 확인하세요\n")
    except KeyboardInterrupt:
        pass
