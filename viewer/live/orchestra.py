"""오케스트레이션 구조: 봇 → 일(항목) → 워커와 봇 사이 메일을 Orca CLI에서 읽는다.

항목 제목·상태, 워커 제목·AI·상태, 메일 종류·시각만 내보낸다.
항목 설명·질문 본문·메일 본문·프롬프트는 읽어도 내보내지 않는다(개인 경로와 컨텍스트가 섞여 있다).
"""

import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

# 봇 이름을 사람이 부르는 이름으로 바꾼다. names.local.json이 없으면 Orca 이름 그대로
def load_names(path):
    try:
        names = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if isinstance(names, dict) and all(isinstance(name, str) for name in names.values()):
        return names
    return {}


NAMES = load_names(Path(__file__).with_name("names.local.json"))
OPEN = {"in_progress", "planned", "needs_you", "waiting"}
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
WINDOW = 3 * 3600  # 이보다 오래된 메일과 끝난 워커는 보이지 않는다
SETTLED = {"completed": "done", "failed": "failed", "stopped": "stopped", "missing": "unknown"}


def alias(sid):
    """map.py sessions()와 같은 규칙: 세션 ID의 짧은 해시가 지도 이름표 id다."""
    return hashlib.sha256(sid.encode()).hexdigest()[:6]


def seconds(value):
    if isinstance(value, (int, float)):
        return value / 1000 if value > 1e11 else value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def mail(messages, chats, now):
    """봇끼리 넘김·질문. 질문은 그 메일을 잇는 답(thread_id)이 오기 전까지 열려 있다."""
    out = []
    for i, m in enumerate(messages):
        payload = m.get("payload")
        if isinstance(payload, str):  # --full은 payload를 JSON 문자열로 준다
            try:
                payload = json.loads(payload)
            except ValueError:
                payload = None
        request = payload.get("botRequest") if isinstance(payload, dict) else None
        at = seconds(m.get("created_at"))
        if not isinstance(request, dict) or m.get("type") not in ("handoff", "question") or not at or now - at > WINDOW:
            continue
        src, dst = m.get("from_handle"), m.get("to_handle")
        answered = replied(messages, i)
        target = chats.get(next(iter(UUID.findall(dst or "")), None))
        out.append(dict(source=NAMES.get(request.get("from"), request.get("from") or "unreadable"),
                        target=target or "unreadable", kind="handoff" if m["type"] == "handoff" else "question",
                        open=m["type"] == "question" and not answered, at=m["created_at"]))
    return out[:6]


def replied(messages, i):
    """inbox는 최신이 먼저다. i번 메일보다 앞(더 최근)에 그 메일을 잇거나 보낸 쪽에게 온 답이 있나."""
    m = messages[i]
    return any(r.get("thread_id") == m.get("id") or (r.get("from_handle") == m.get("to_handle")
               and r.get("to_handle") == m.get("from_handle")) for r in messages[:i])


def asking(messages, now):
    """답을 기다리는 워커: 워커(dispatch:…)가 보낸 질문 뒤로 그 워커에게 온 메일이 없다."""
    out = set()
    for i, m in enumerate(messages):
        src = m.get("from_handle") or ""
        at = seconds(m.get("created_at"))
        if m.get("type") == "question" and src.startswith("dispatch:") and at and now - at <= WINDOW \
                and not replied(messages, i) and not any(r.get("to_handle") == src for r in messages[:i]):
            out.add(src[9:])
    return out


def board(orca, groups, now=None):
    """groups: map.sessions()의 {경로: [{id, sid, …}]}. 이 레포 워커만 지도 이름표 id(who)를 받는다."""
    now = now or time.time()
    here = {a["sid"].removeprefix("orca_session_id:"): a["id"] for agents in (groups or {}).values() for a in agents}
    bots = orca("bot", "list")["bots"]
    names = [b["name"] for b in bots if isinstance(b.get("name"), str) and not b.get("paused")][:6]

    def safe(*args):
        try:
            return orca(*args)
        except Exception:  # 하나를 못 읽어도 나머지는 보인다
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        # 끝난 항목에 후속 워커가 붙기도 해서 끝난 것까지 최근 40개를 읽는다
        jobs = {(n, "item"): pool.submit(safe, "bot", "item", "list", "--bot", n, "--all", "--limit", "40") for n in names}
        jobs.update({(n, "work"): pool.submit(safe, "bot", "work", "list", "--bot", n) for n in names})
        jobs.update({(n, "chats"): pool.submit(safe, "bot", "chats", "--bot", n) for n in names})
        inbox = pool.submit(safe, "orchestration", "inbox", "--limit", "80", "--full")
        got = {k: v.result() for k, v in jobs.items()}
        messages = (inbox.result() or {}).get("messages") or []
        chats = {c["id"]: NAMES.get(n, n) for n in names for c in (got[(n, "chats")] or {}).get("chats") or []
                 if isinstance(c.get("id"), str)}
        mine = {n: {w["dispatchId"]: w for w in (got[(n, "work")] or {}).get("items") or []
                    if isinstance(w.get("dispatchId"), str)} for n in names}
        work = {d: w for ws in mine.values() for d, w in ws.items()}
        waiting = asking(messages, now)
        # 일하는 워커만 세션·작업 공간을 더 묻는다(지도 이름표와 잇기)
        live = [d for d, w in work.items() if w.get("state") == "working"][:12]
        shows = dict(zip(live, pool.map(lambda d: safe("orchestration", "worker-show", "--dispatch", d, "--full"), live)))

    def worker(link):
        dispatch = link.get("latest") or link.get("ref")
        w = work.get(dispatch, {})
        state = w.get("state") or link.get("state")
        started = seconds(w.get("startedAt") or link.get("startedAt")) or 0
        if state != "working" and now - (seconds(link.get("settledAt")) or started) > WINDOW:
            return None
        show = shows.get(dispatch) or {}
        d = show.get("dispatch") or {}
        sids = UUID.findall(f'{d.get("processIncarnation") or ""} {d.get("assigneePaneKey") or ""}')
        who = next((here[s] for s in sids if s in here), None)
        # 작업 공간 이름만으로는 어느 레포인지 몰라 경로의 마지막 폴더 이름을 앞에 붙인다
        path = ((show.get("projection") or {}).get("workspace") or {}).get("id") or ""
        repo = path.rpartition("::")[2].rstrip("/").rpartition("/")[2] if "::" in path else None
        space = " · ".join(dict.fromkeys(x for x in (repo, w.get("workspace")) if x)) or None
        agent = w.get("agent") or ((show.get("projection") or {}).get("provider") or {}).get("id")
        if state == "working":
            state = "wait" if dispatch in waiting else "working"
        else:
            state = SETTLED.get(state, "unknown")
        return dict(id=dispatch, title=str(w.get("title") or link.get("title") or "")[:80],
                    agent=agent if agent in ("claude", "codex") else "unknown", state=state,
                    space=space, here=who is not None, who=who, started=started)

    out = []
    for n in names:
        page = got[(n, "item")]
        items = None
        if page is not None:
            items, seen = [], set()
            for item in page.get("items") or []:
                workers = [x for x in (worker(l) for l in item.get("links") or [] if l.get("kind") == "dispatch") if x]
                active = any(x["state"] in ("working", "wait") for x in workers)
                seen.update(x["id"] for x in workers if active or item.get("status") in OPEN)
                # 끝난 항목이라도 일하는 워커가 붙어 있으면(후속 dispatch) 보인다
                if item.get("status") not in OPEN and not active:
                    continue
                workers.sort(key=lambda x: (x["state"] not in ("working", "wait"), -x["started"]))
                items.append(dict(number=item.get("number"), title=str(item.get("title") or "")[:80],
                                  status=item["status"], workers=workers[:5]))
            # 어느 항목에도 이어지지 않은 일하는 워커도 빠뜨리지 않는다
            loose = [x for x in (worker(dict(latest=d, state=w.get("state"), title=w.get("title")))
                                 for d, w in mine.get(n, {}).items() if w.get("state") == "working" and d not in seen) if x]
            if loose:
                items.append(dict(number=None, title="Work started without an item", status="loose", workers=loose[:5]))
        bot = next(b for b in bots if b.get("name") == n)
        out.append(dict(name=NAMES.get(n, n), agent=bot.get("agent"), items=items[:6] if items is not None else None,
                        work=page is not None and got[(n, "work")] is not None))
    return dict(bots=out, mail=mail(messages, chats, now) if messages else [], inbox=bool(messages))
