"""Read recent transcripts and attach their events to local Orca sessions."""
from collections import deque
import hashlib
from datetime import datetime, timezone
import os
import stat
from pathlib import Path
import time

from .events import time_of
from .paths import PRIVATE_PATH, to_node
from .sources import ADAPTERS, FOLDERS, HEAD, MARKER, metadata
from .tail import Tail

WINDOW = 600


def connect(kind, cwd, marker, groups):
    root = next((root for root in sorted(groups, key=lambda p: -len(p.parts))
                 if cwd is not None and (cwd == root or root in cwd.parents)), None)
    if marker:
        for path, agents in groups.items():
            for agent in agents:
                if (agent["agent"] == kind and agent.get("sid", "").lower().removeprefix("orca_session_id:")
                        == marker.removeprefix("orca_session_id:")
                        and (cwd is None or root == path)):
                    return path, agent["id"]
        return root, None
    candidates = [a["id"] for a in groups.get(root, ()) if a["agent"] == kind]
    return root, candidates[0] if len(candidates) == 1 else None


class LiveLogs:
    def __init__(self, nodes, tracked, homes=None):
        self.files = {node["file"]: i for i, node in enumerate(nodes)}
        self.tracked = tracked
        self.homes = homes if homes is not None else {
            "claude": Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"),
            "codex": Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex"),
        }
        self.tail = Tail()
        self.sources = {}
        self.pending = {}
        self.seen = {}
        self.moves = deque(maxlen=500)
        self.seq = 0
        self.health = {kind: dict(at=None, unknown=0, skipped=0) for kind in ADAPTERS}
        self.unlinked = 0

    def source_metadata(self, path, info, cwd_of):
        identity = info.st_dev, info.st_ino
        cached = self.sources.get(path)
        if (cached is None or cached[0] != identity or info.st_size < cached[1]
                or (cached[1] < HEAD and cached[1] != info.st_size and cached[3] is None)):
            cwd, marker = metadata(path, cwd_of)
            cwd = cwd.resolve() if cwd is not None and cwd.is_absolute() else None
        else:
            _, _, cwd, marker = cached
        self.sources[path] = identity, info.st_size, cwd, marker
        return cwd, marker

    def scan(self, groups):
        now = time.time()
        cutoff = now - WINDOW
        checked_at = datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds")
        self.seen = {key: at for key, at in self.seen.items() if at >= cutoff}
        logs, batch, active = {}, [], set()
        origins, unlinked = {}, set()
        tracked = {}

        def is_tracked(root, path):
            if root not in tracked:
                tracked[root] = self.tracked(root)
            return path in tracked[root]

        for kind, (discover, cwd_of, parse) in ADAPTERS.items():
            health = self.health[kind]
            folder = self.homes[kind] / FOLDERS[kind]
            ok, unreadable = False, folder.is_dir() and not os.access(folder, os.R_OK | os.X_OK)
            if groups is not None:
                try:
                    for path, origin in discover(self.homes[kind], groups):
                        try:
                            info = path.stat()
                            if info.st_mtime < cutoff:
                                continue
                            if not stat.S_ISREG(info.st_mode):
                                unreadable = True
                                continue
                            active.add(path)
                            if origin not in origins:
                                origin_info = info if origin == path else origin.stat()
                                if not stat.S_ISREG(origin_info.st_mode):
                                    unreadable = True
                                    continue
                                origins[origin] = self.source_metadata(origin, origin_info, cwd_of)
                            cwd, marker = origins[origin]
                            previous, offset = self.tail.positions.get(path, (None, 0))
                            if previous != (info.st_dev, info.st_ino) or info.st_size < offset:
                                self.pending.pop(path, None)
                            root, who = connect(kind, cwd, marker, groups)
                            if root is None:
                                continue
                            # Orca에 이 종류의 세션이 하나도 없는 작업 공간(터미널에서 직접 연 claude -p 등)은
                            # 기록 파일마다 짧은 별칭을 붙여 보인다. Orca가 띄운 표시(marker)가 있는데 아직 못 이은 기록과 여럿 중 누군지 모르는 기록은 버린다
                            if who is None and not marker and not any(a["agent"] == kind for a in groups.get(root, ())):
                                who = hashlib.sha256(os.fsencode(origin)).hexdigest()[:6]
                            if who is None:
                                unlinked.add(origin)
                                continue
                            lines, skipped = self.tail.read(path, since=cutoff)
                            moves, unknown = parse(
                                lines, pending=self.pending.setdefault(path, {}), root=root,
                                offsets=self.tail.offsets, transcript_cwd=cwd, is_tracked=lambda name: is_tracked(root, name),
                            )
                            ok = True
                            health["unknown"] += unknown
                            health["skipped"] += skipped
                            for move in moves:
                                at = time_of(move["at"])
                                key = origin, move["key"]
                                if at is None or at < cutoff or key in self.seen:
                                    continue
                                op, target = move["op"], move["path"]
                                position = to_node(target, root, self.files) if target is not None else None
                                if target is not None and (position is None or
                                        ("outside" in position and PRIVATE_PATH.search(target))):
                                    continue
                                self.seen[key] = min(at, now)
                                public = dict(who=who, agent=kind, at=move["at"], op=op, node=None, outside=None)
                                if position and op != "fail":
                                    if not MARKER.search(position.get("outside", "")):
                                        public.update(position)
                                batch.append((at, public))
                        except (OSError, RuntimeError):
                            unreadable = True
                except OSError:
                    unreadable = True
            if ok:
                health["at"] = checked_at
            last_success = time_of(health["at"])
            state = ("unreadable" if unreadable else "none" if last_success is None else
                     "stale" if last_success < cutoff else "ok")
            logs[kind] = dict(health, state=state)

        for _, public in sorted(batch, key=lambda item: item[0]):
            self.seq += 1
            self.moves.append(dict(public, seq=self.seq))
        if groups is not None:
            self.unlinked = len(unlinked)
            for cache, retained in ((self.sources, origins.keys()), (self.tail.positions, active),
                                    (self.pending, active)):
                for path in cache.keys() - retained:
                    del cache[path]
        return dict(moves=[m for m in self.moves if time_of(m["at"]) >= cutoff],
                    unlinked=self.unlinked, logs=logs,
                    logAt=max((h["at"] for h in logs.values() if h["at"]), default=None))
