import hashlib
import json
import unittest
from unittest.mock import patch

from live.orchestra import board

NOW = 1_800_000_000
SID = "11111111-2222-3333-4444-555555555555"
OTHER = "99999999-2222-3333-4444-555555555555"
HOME_A, HOME_B = "aaaaaaaa-0000-0000-0000-000000000001", "bbbbbbbb-0000-0000-0000-000000000002"


def iso(t):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")


def link(ref, state, title):
    return dict(kind="dispatch", ref=ref, latest=ref, state=state, title=title, startedAt=(NOW - 60) * 1000,
                settledAt=None)


ITEMS = {
    "lead-bot": [
        dict(number=155, title="지도 다음 단계", status="needs_you", description="문서 비밀 경로",
             question={"text": "질문 본문"}, links=[link("ctx_here", "working", "이 레포 일"),
                                                  link("ctx_away", "working", "다른 레포 일")]),
        dict(number=157, title="끝난 일", status="done", links=[link("ctx_follow", "working", "후속 일")]),
        dict(number=100, title="오래전 일", status="done", links=[link("ctx_old", "completed", "옛 일")]),
    ],
    "review-bot": None,  # 읽을 수 없음
}
WORK = {
    "lead-bot": [
        dict(dispatchId="ctx_here", title="이 레포 일", agent="claude", state="working", workspace="demo",
             startedAt=(NOW - 60) * 1000),
        dict(dispatchId="ctx_away", title="다른 레포 일", agent="codex", state="working", workspace="main",
             startedAt=(NOW - 50) * 1000),
        dict(dispatchId="ctx_follow", title="후속 일", agent="claude", state="working", workspace="x",
             startedAt=(NOW - 40) * 1000),
        dict(dispatchId="ctx_loose", title="떠도는 일", agent="codex", state="working", workspace="y",
             startedAt=(NOW - 30) * 1000),
    ],
    "review-bot": [],
}
SHOW = {
    "ctx_here": dict(dispatch=dict(processIncarnation="structured:" + SID),
                     projection=dict(workspace=dict(id="r::/w/demo"))),
    "ctx_away": dict(dispatch=dict(processIncarnation="structured:" + OTHER),
                     projection=dict(workspace=dict(id="r::/w/docs"))),
}
INBOX = [  # 최신이 먼저
    dict(id="m4", type="question", from_handle="dispatch:ctx_away", to_handle="run:r", created_at=iso(NOW - 10),
         payload={"question": "워커 질문 본문"}),
    dict(id="m3", type="status", from_handle="orca_session_id:" + HOME_B, to_handle="run:r",
         thread_id="m1", created_at=iso(NOW - 20), body="답 본문"),
    dict(id="m2", type="question", from_handle="orca_session_id:" + HOME_A, to_handle="orca_session_id:" + HOME_B,
         created_at=iso(NOW - 30), payload=json.dumps({"botRequest": {"from": "lead-bot"}}), body="열린 질문 본문"),
    dict(id="m1", type="handoff", from_handle="orca_session_id:" + HOME_A, to_handle="orca_session_id:" + HOME_B,
         created_at=iso(NOW - 40), payload=json.dumps({"botRequest": {"from": "lead-bot"}})),
]


def fake(*args):
    if args[:2] == ("bot", "list"):
        return dict(bots=[dict(name="lead-bot", agent="claude"), dict(name="review-bot", agent="codex")])
    if args[:3] == ("bot", "item", "list"):
        items = ITEMS[args[4]]
        if items is None:
            raise ValueError("읽을 수 없음")
        return dict(items=items)
    if args[:3] == ("bot", "work", "list"):
        return dict(items=WORK[args[4]])
    if args[:2] == ("bot", "chats"):
        return dict(chats=[dict(id=HOME_A)] if args[3] == "lead-bot" else [dict(id=HOME_B)])
    if args[:2] == ("orchestration", "inbox"):
        return dict(messages=INBOX)
    if args[:2] == ("orchestration", "worker-show"):
        return SHOW.get(args[3], {})
    raise AssertionError(args)


class BoardTest(unittest.TestCase):
    def setUp(self):
        alias = hashlib.sha256(SID.encode()).hexdigest()[:6]
        self.alias = alias
        with patch("live.orchestra.NAMES", {"lead-bot": "담당봇", "review-bot": "리뷰봇"}):
            self.out = board(fake, {"/w/demo": [dict(id=alias, sid=SID)]}, now=NOW)

    def test_bot_item_worker_groups(self):
        lead, review = self.out["bots"]
        self.assertEqual((lead["name"], review["name"]), ("담당봇", "리뷰봇"))
        self.assertIsNone(review["items"])  # 못 읽으면 None, 화면은 '읽을 수 없음'
        items = {i["number"]: i for i in lead["items"]}
        # 사용자 대기 항목은 그 상태가 항목에 실린다
        self.assertEqual(items[155]["status"], "needs_you")
        here, away = sorted(items[155]["workers"], key=lambda w: w["id"] != "ctx_here")
        self.assertEqual((here["who"], here["here"], here["state"]), (self.alias, True, "working"))
        # 다른 레포 워커도 보이고, 지도 이름표는 없으며, 답을 기다린다
        self.assertEqual((away["who"], away["here"], away["state"], away["space"]),
                         (None, False, "wait", "docs · main"))
        # 끝난 항목에 붙은 후속 워커, 항목 없는 워커도 빠지지 않는다. 오래 끝난 항목은 빠진다
        self.assertEqual([w["id"] for w in items[157]["workers"]], ["ctx_follow"])
        self.assertEqual([w["id"] for w in items[None]["workers"]], ["ctx_loose"])
        self.assertNotIn(100, items)

    def test_mail_and_privacy(self):
        mail = self.out["mail"]
        self.assertEqual([(m["kind"], m["source"], m["target"], m["open"]) for m in mail],
                         [("question", "담당봇", "리뷰봇", True), ("handoff", "담당봇", "리뷰봇", False)])
        text = json.dumps(self.out, ensure_ascii=False)
        for secret in ("문서 비밀 경로", "질문 본문", "답 본문", "열린 질문 본문"):
            self.assertNotIn(secret, text)


if __name__ == "__main__":
    unittest.main()
