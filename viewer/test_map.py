from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import os
import re
import json
import shutil
import subprocess
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
import socket
from threading import Barrier, Thread
import tempfile
import unittest
from unittest.mock import patch

import map as viewer

# 개인 지도(skills.json, journey.json)는 공개판에 없다. 없으면 그 지도를 읽는 테스트를 건너뛴다
personal = lambda name: unittest.skipUnless((viewer.HERE / name).exists(), f"{name} is personal")
chrome = unittest.skipUnless(shutil.which("node") and Path(os.environ.get(
    "CHROME_BIN", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")).exists(), "node·Chrome 없음")
from test_transcripts import claude, codex, row


def commit_all(repo):
    viewer.git(repo, "add", ".")
    viewer.git(repo, "-c", "user.name=test", "-c", "user.email=test@localhost", "-c", "commit.gpgsign=false", "commit", "-qm", "init")
    return viewer.git(repo, "rev-parse", "HEAD").decode().strip()


class WorkMapTest(unittest.TestCase):
    @personal("skills.json")
    def test_design_skill_map_uses_pipeline_with_public_replay(self):
        spec = json.loads((viewer.HERE / "skills.json").read_text())
        repo = viewer.HERE.parents[3]
        graph, lines = viewer.structure(repo, spec)
        self.assertEqual(graph["copy"], spec["copy"])
        with self.assertRaises(viewer.MapInputError):
            viewer.structure(repo, dict(spec, copy=[]))
        self.assertIn("1 inputs → 3 pipeline stages", viewer.ask(graph, lines, ""))
        self.assertIn("→ 2 outputs", viewer.ask(graph, lines, ""))

        with patch.object(viewer, "BoardServer"), \
                patch.object(viewer, "Activity") as activity, patch("builtins.print"):
            viewer.serve(repo, dict(spec, demo=True), 0)
            activity.assert_not_called()

    def test_entry_boundaries_keep_distinct_evidence_indices(self):
        step = dict(label="설정", lane="입력", file="src.py", line=1)
        route = dict(title="조회", question="어디서 읽나?", steps=[step])
        spec = dict(question="레포", commit="1" * 40, routes=[route, route])
        with patch.object(viewer, "git", return_value=b"commit"), \
                patch.object(viewer, "read_step", return_value=(step, "read()")):
            graph, lines = viewer.structure(Path("."), spec)
            self.assertEqual([(r["start"], r["end"]) for r in graph["entries"]], [(0, 1), (1, 2)])
            self.assertEqual(len(graph["nodes"]), len(lines))
            with self.assertRaises(viewer.MapInputError):
                viewer.structure(Path("."), dict(spec, routes=[route] * 6))

    @personal("journey.json")
    def test_ask_answers_flow_and_one_file_in_text(self):
        spec = json.loads((viewer.HERE / "journey.json").read_text())
        steps = [dict(label=s["label"], file=s["file"], line=s["line"]) for s in spec["steps"]]
        graph = dict(map=viewer.read_map(spec["map"], steps), nodes=steps)
        lines = ["x" * 120] * len(steps)
        summary = viewer.ask(graph, lines, "")
        self.assertIn("인풋 4개 → 파이프라인 4단계(작업 환경 맞추기 → 아침 자료 모으기 → 오늘 할 일 나누기 → 하루 기록 정리하기) → 아웃풋 3개", summary)
        one = viewer.ask(graph, lines, "lib/morning-job.sh")
        self.assertIn("at: 2단계 · 아침 자료 모으기 · 1번째 · morning-job.sh", one)
        self.assertIn("/lib/morning-job.sh:12", one)
        self.assertTrue(all(len(row) < 200 for row in one.splitlines()))
        self.assertIn("x" * 120, viewer.ask(graph, lines, "lib/morning-job.sh", full=True))
        self.assertIn("지도에 없음", viewer.ask(graph, lines, "nope.js"))
        self.assertIn("error:", viewer.ask(dict(nodes=steps), lines, ""))

    @personal("journey.json")
    def test_whole_map_of_another_repo_carries_validated_nodes(self):
        spec = json.loads((viewer.HERE / "journey.json").read_text())
        steps = [dict(label=s["label"]) for s in spec["steps"]]
        data = viewer.read_map(spec["map"], steps)
        self.assertEqual([c[0] for c in data["columns"]], ["input", "stage", "stage", "stage", "stage", "output"])
        # 네 번째 칸 값은 칸 머리를 펼치면 보이는 자세한 설명이다(선택)
        self.assertTrue(all(len(c) == 4 for c in data["columns"]))
        viewer.read_map(dict(spec["map"], columns=[c[:3] for c in spec["map"]["columns"]]), steps)
        columns = spec["map"]["columns"]
        # 칸은 인풋·아웃풋 사이에 단계 0~6개, 모두 2~8칸까지 받는다
        viewer.read_map(dict(spec["map"], columns=columns[:-1] + [columns[1]] * 2 + columns[-1:]), steps)
        for broken in (dict(spec["map"], edges=["pf>zz"]), dict(spec["map"], columns=columns[1:]),
                       dict(spec["map"], columns=columns[:-1] + [columns[1]] * 3 + columns[-1:]),
                       dict(spec["map"], columns=[columns[0], columns[-1]] + columns[1:-1]),
                       dict(spec["map"], nodes=spec["map"]["nodes"][:1] * 2),
                       dict(spec["map"], columns=[c[:3] + ["x" * 201] for c in columns])):
            with self.assertRaises(viewer.MapInputError):
                viewer.read_map(broken, [])
        with self.assertRaises(viewer.MapInputError):
            viewer.read_map(spec["map"], [dict(label="pf>zz")])

    def test_arrange_sorts_files_inside_folder_groups_only(self):
        # 인풋 칸 두 파일이 다음 칸 두 파일과 엇갈려 이어진다. 묶음 안에서만 순서를 바꿔 풀고, 칸·묶음 순서는 그대로 둔다
        nodes = [["a", 0, 0, 0, "a", "", "x/"], ["b", 1, 0, 0, "b", "", "x/"], ["z", 2, 0, 0, "z", "", "y/"],
                 ["c", 0, 1, 0, "c", "", "w/"], ["d", 1, 1, 0, "d", "", "w/"]]
        out = viewer.arrange(nodes, ["a>d", "b>c", "z>c"])
        self.assertEqual([n[0] for n in out], ["b", "a", "z", "c", "d"])
        self.assertEqual([(n[0], n[1], n[2], n[6]) for n in out if n[0] == "z"], [("z", 2, 0, "y/")])
        self.assertEqual(viewer.arrange(nodes, ["a>c", "b>d"])[:2], [["a", 0, 0, 0, "a", "", "x/"], ["b", 1, 0, 0, "b", "", "x/"]])

    @personal("journey.json")
    def test_explicit_node_evidence_owns_its_file_for_ask_and_live(self):
        steps = [dict(label="ex>fi", file="src/app.ts"), dict(label="fi", file="src/app.ts"), dict(label="ex", file="src/app.ts"),
                 dict(label="fi>ot", file="src/other.ts")]
        self.assertEqual(viewer.file_owners(steps), {"src/app.ts": "fi", "src/other.ts": "fi"})

    @personal("journey.json")
    def test_static_open_never_reads_sessions(self):
        spec = json.loads((viewer.HERE / "journey.json").read_text())
        graph = dict(commit=spec["commit"], question="q", nodes=[dict(file="a.js", line=1, label="pf")],
                     map=dict(title="t", intro="i", columns=[], nodes=[], edges=[], scenes=[]))
        with patch.object(viewer, "structure", return_value=(graph, ["x"])), patch.object(viewer, "git", return_value=b"0" * 40), \
                patch.object(viewer, "BoardServer"), patch.object(viewer, "Activity") as activity, patch("builtins.print"):
            viewer.serve(Path("."), dict(spec, view="a6"), 0, static=True)
            activity.assert_not_called()
        self.assertTrue(graph["static"])

    @chrome
    def test_card_leaves_rows_reachable_and_universe_works_by_keyboard(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            viewer.git(repo, "init", "-q")
            (repo / "a.js").write_text("go()\n")
            ids = "bcdefgh"
            spec = dict(commit=commit_all(repo), question="q", view="a6",
                        steps=[dict(label="a", lane="파일 근거", file="a.js", line=1)],
                        map=dict(title="t", intro="i", edges=["a>b"], columns=[["input", "입력", "들어옴"], ["output", "결과", "남음"]],
                                 nodes=[["a", 0, 0, 0, "a.js", "입력", "src/"]]
                                 + [[i, k, 1, 0, i + ".js", "결과", "out/"] for k, i in enumerate(ids)]))
            (repo / "map.json").write_text(json.dumps(spec))
            (repo / "probe.js").write_text("""(async () => {
  const $ = id => document.getElementById(id), wait = () => new Promise(r => setTimeout(r, 400));
  const rows = [...document.querySelectorAll('#columns .file')], last = rows.at(-1);
  last.click(); await wait();
  const clear = last.getBoundingClientRect().bottom <= $('proof').offsetTop;
  // 카드 크기가 같은 다른 줄에서 옮겨 와도 올라온다
  last.click(); rows.at(-2).click(); await wait(); document.querySelector('#columns').scrollTop = 0; last.click(); await wait();
  const moved = last.getBoundingClientRect().bottom <= $('proof').offsetTop;
  last.click(); $('view').click(); await wait();
  const canvas = document.querySelector('#universe canvas'), seen = new Set();
  canvas.focus();
  const key = key => canvas.dispatchEvent(new KeyboardEvent('keydown', {key, bubbles: true, cancelable: true}));
  for (let i = 0; i < 10; i++) { key('ArrowRight'); seen.add(document.querySelector('#universe .info strong').textContent); }
  for (let i = 0; i < 2; i++) key('ArrowRight');  // src/, a.js
  key('Enter'); const opened = !$('proof').hidden && $('proof').querySelector('strong').textContent;
  key('Escape');
  return {clear, moved, focused: document.activeElement === canvas, seen: seen.size, opened, closed: $('proof').hidden};
})()""")
            server = subprocess.Popen([sys.executable, viewer.HERE / "map.py", repo, repo / "map.json", "--static"],
                                      stdout=subprocess.PIPE, text=True)
            try:
                result = subprocess.run(["node", viewer.HERE / "lines.mjs", server.stdout.readline().strip(), "--width", "1000",
                                         "--height", "620", "--eval", repo / "probe.js"], capture_output=True, text=True, timeout=60)
            finally:
                server.kill()
                server.communicate()
            line = next((x for x in result.stdout.splitlines() if x.startswith("eval: ")), result.stdout + result.stderr)
            # 점은 파일 8개와 폴더 2개다
            self.assertEqual(json.loads(line.removeprefix("eval: ")),
                             dict(clear=True, moved=True, focused=True, seen=10, opened="a.js · evidence", closed=True))

    def test_server_keeps_a_burst_of_connections(self):
        # Chrome은 연결을 한꺼번에 연다. 받기 전에 쌓인 연결이 끊기면 빈 보드가 된다
        class Ok(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        with viewer.BoardServer(("127.0.0.1", 0), Ok) as server:
            clients = [socket.create_connection(server.server_address, timeout=5) for _ in range(32)]
            for client in clients:
                client.sendall(b"GET / HTTP/1.0\r\n\r\n")
            Thread(target=server.serve_forever, daemon=True).start()
            replies = [client.recv(12) for client in clients]
            for client in clients:
                client.close()
            server.shutdown()
        self.assertEqual(replies, [b"HTTP/1.0 200"] * 32)

    def test_evidence_line_refuses_home_paths_in_every_file_type(self):
        cases = {'open("~/notes/a.md")': False, "cat ~/.zshrc": False, "ls ~someone/x": False, "open('~Alice/review.txt')": False,
                 "경로는~/notes": False, "cd /home/someone/x": False, "a = b~/c": True,
                 # import 별칭도 예외가 없다
                 'import {a} from "~/lib/a"': False, '} from "~/lib"': False, "const a = require('~/lib/a')": False,
                 # 공개 URL의 ~이름은 홈 경로가 아니다
                 'open("https://example.com/~alice/docs")': True, "https://example.com/~alice/docs ~/notes": False,
                 "https://example.com/a?file=~/notes": False,
                 "a" * 500: True, "a" * 501: False}
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            viewer.git(repo, "init", "-q")
            for name in ("a.ts", "a.md"):
                (repo / name).write_text("\n".join(cases) + "\n")
            commit = commit_all(repo)
            for name in ("a.ts", "a.md"):
                for number, (line, allowed) in enumerate(cases.items(), 1):
                    with self.subTest(file=name, line=line):
                        step = dict(label="a", lane="파일 근거", file=name, line=number)
                        if allowed:
                            self.assertEqual(viewer.read_step(repo, commit, step, 1, False)[1], line)
                        else:
                            with self.assertRaises(viewer.MapInputError):
                                viewer.read_step(repo, commit, step, 1, False)

    def test_map_errors_name_the_entry_and_ask_lists_missing_evidence(self):
        data = dict(title="t", intro="i", edges=["a>b", "b>c"], columns=[["input", "x", "x"], ["output", "y", "y"]],
                    nodes=[[i, k, int(k > 0), 0, i, "d", "f/"] for k, i in enumerate("abcd")])
        steps = [dict(label="a>b", file="a.js", line=1)]
        for broken, number in ((dict(nodes=data["nodes"][:2] + [["c", 0, 1, 0, "c", "d" * 65, "f/"]]), "nodes #3"),
                               (dict(nodes=data["nodes"][:1] * 2), "nodes #2"), (dict(edges=["a>b", "a>z"]), "edges #2")):
            with self.assertRaisesRegex(viewer.MapInputError, number):
                viewer.read_map(dict(data, **broken), steps)
        with self.assertRaisesRegex(viewer.MapInputError, "steps #1"):
            viewer.read_map(data, [dict(label="z")])
        graph = dict(map=viewer.read_map(data, steps), nodes=steps)
        self.assertIn("missing[3]: b>c c d", viewer.ask(graph, ["go()"], ""))
        steps += [dict(label=x, file="a.js", line=1) for x in ("b>c", "d")]
        self.assertNotIn("missing", viewer.ask(graph, ["go()"] * 3, ""))

    def test_ask_fails_on_main_edges_without_evidence_but_the_map_still_opens(self):
        with tempfile.TemporaryDirectory() as directory:
            repo, route = Path(directory) / "repo", Path(directory) / "map.json"
            repo.mkdir()
            viewer.git(repo, "init", "-q")
            (repo / "a.js").write_text("go()\n")
            spec = dict(commit=commit_all(repo), question="q", view="a6",
                        map=dict(title="t", intro="i", edges=["a>b:main", "b>c:main", "a>c"],
                                 columns=[["input", "x", "x"], ["output", "y", "y"]],
                                 nodes=[[i, k, int(k > 0), 0, i, "d", "f/"] for k, i in enumerate("abc")]))

            def ask(*labels, query=()):
                spec["steps"] = [dict(label=x, lane="l", file="a.js", line=1) for x in labels]
                route.write_text(json.dumps(spec))
                return subprocess.run([sys.executable, viewer.__file__, repo, route, "--ask", *query], capture_output=True, text=True)

            broken = ask("a>b", "c")
            self.assertEqual(broken.returncode, 1, broken.stdout + broken.stderr)
            self.assertRegex(broken.stdout, r"(?m)^error: .*\bb>c\b")
            self.assertNotRegex(broken.stdout, r"(?m)^error: .*a>[bc]")
            self.assertIn("missing[1]: a>c", broken.stdout)  # 보조 선은 missing 줄로만 알린다
            self.assertEqual(ask("a>b", "c", query=["a.js"]).returncode, 0)
            self.assertIn("map", viewer.structure(repo, spec)[0])  # 보드를 여는 길은 막지 않는다
            fixed = ask("a>b", "b>c")
            self.assertEqual((fixed.returncode, "error:" in fixed.stdout), (0, False))
            self.assertIn("missing[1]: a>c", fixed.stdout)

    @chrome
    def test_check_lines_counts_rendered_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            viewer.git(repo, "init", "-q")
            for name in ("in.js", "run.js", "out.js"):
                (repo / name).write_text("go()\n")
            commit = commit_all(repo)
            spec = dict(commit=commit, question="q", view="a6", steps=[
                dict(label="i>r", lane="코드 호출", file="in.js", line=1), dict(label="r>o", lane="파일 쓰기", file="run.js", line=1)],
                map=dict(title="t", intro="i", edges=["i>r", "r>o"],
                         columns=[["input", "입력", "들어옴"], ["stage", "실행", "돎"], ["output", "결과", "남음"]],
                         nodes=[["i", 0, 0, 0, "in.js", "입력", "src/"], ["r", 0, 1, 0, "run.js", "실행", "src/"],
                                ["o", 0, 2, 0, "out.js", "결과", "src/"]]))
            (repo / "map.json").write_text(json.dumps(spec))
            result = subprocess.run([sys.executable, viewer.HERE / "map.py", repo, repo / "map.json", "--check-lines"],
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("lines: 2 · overlap 0 · crossing 0/2 · text 0 · clump 0 · screen 1440x900", result.stdout)
            # 연결이 없는 지도도 칸이 그려지면 선 0개로 잰다
            spec["map"]["edges"], spec["steps"] = [], [dict(label="i", lane="파일 근거", file="in.js", line=1)]
            (repo / "map.json").write_text(json.dumps(spec))
            result = subprocess.run([sys.executable, viewer.HERE / "map.py", repo, repo / "map.json", "--check-lines"],
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("lines: 0 ·", result.stdout)

    def test_demo_never_initializes_local_activity(self):
        graph = dict(commit="0" * 40, nodes=[dict(file="sample.js", line=1)])
        with patch.object(viewer, "structure", return_value=(graph, ["sample()"])), \
                patch.object(viewer, "BoardServer"), \
                patch.object(viewer, "Activity") as activity, patch("builtins.print"):
            viewer.serve(Path("."), dict(demo=True, commit=graph["commit"], restore={}), 0)
            activity.assert_not_called()

    def test_skill_map_reads_second_source_and_replays_without_local_activity(self):
        def commit(repo, name, text):
            viewer.git(repo, "init", "-q")
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(text)
            viewer.git(repo, "add", ".")
            viewer.git(repo, "-c", "user.name=test", "-c", "user.email=test@localhost",
                       "-c", "commit.gpgsign=false", "commit", "-qm", "init")
            return viewer.git(repo, "rev-parse", "HEAD").decode().strip()

        with tempfile.TemporaryDirectory() as directory:
            repo, docs = Path(directory) / "repo", Path(directory) / "docs"
            repo.mkdir(), docs.mkdir()
            head = commit(repo, "skills/ux/SKILL.md", "name: ux\n")
            pin = commit(docs, "roles/writer.md", "# Writer\n- UX: `ux-copy`\n")
            steps = [dict(label="wr", lane="역할", source="docs", file="roles/writer.md", line=2),
                     dict(label="ux", lane="스킬", file="skills/ux/SKILL.md", line=1),
                     dict(label="wr>ux", lane="스킬 지정", source="docs", file="roles/writer.md", line=2)]
            spec = dict(commit=head, question="스킬", view="a6", map="skills", sources=dict(docs=pin),
                        skills={"ux-copy": "ux"}, steps=steps)
            graph, lines = viewer.structure(repo, spec, dict(docs=docs))
            self.assertEqual(lines, ["- UX: `ux-copy`", "name: ux", "- UX: `ux-copy`"])
            self.assertEqual([n.get("commit") for n in graph["nodes"]], [pin, None, pin])
            with self.assertRaises(viewer.MapInputError):
                viewer.structure(repo, spec)
            with self.assertRaises(viewer.MapInputError):
                viewer.structure(repo, dict(spec, steps=[dict(steps[0], source="other")]), dict(docs=docs))
            files = viewer.skill_files(graph, spec["skills"])
            self.assertEqual([(f["file"], f["id"]) for f in files],
                             [("roles/writer.md", "wr"), ("skills/ux/SKILL.md", "ux"), ("skill:ux-copy", "ux")])
            with self.assertRaises(viewer.MapInputError):
                viewer.skill_files(graph, {"ux-copy": "missing"})
            clock = [100.0]
            replay = viewer.Replay(dict(agents=[dict(id="0d0e01", agent="claude")],
                                        moves=[[0, "0d0e01", "wr", "read"], [4, "0d0e01", "ux", "skill"]], rest=2),
                                   files, clock=lambda: clock[0])
            clock[0] = 102
            first = replay.snapshot()
            self.assertEqual([(m["node"], m["op"], m["seq"]) for m in first["moves"]], [(0, "read", 1)])
            clock[0] = 107  # 한 바퀴(6초)를 돌면 순번이 이어져 늘어난다
            self.assertEqual([(m["node"], m["seq"]) for m in replay.snapshot(after=1)["moves"]], [(0, 3)])
            self.assertEqual(first["rows"][0]["agents"], [dict(id="0d0e01", agent="claude", state="working")])
            demo = dict(spec, demo=True)
            with patch.object(viewer, "BoardServer"), patch.object(viewer, "Activity") as activity, \
                    patch.object(viewer, "Replay") as replayed, patch("builtins.print"):
                viewer.serve(repo, demo, 0, dict(docs=docs))
                activity.assert_not_called()
                replayed.assert_called_once()

    def test_design_sources_and_private_cli_diagnostics(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            viewer.git(repo, "init", "-q")
            sources = ("ui.css", "ui.scss", "ui.html", "ui.vue", "ui.svelte", ".github/ci.yml", ".claude/rules.md")
            (repo / ".github").mkdir()
            (repo / ".claude").mkdir()
            for name in sources:
                (repo / name).write_bytes(b"/* a\fb */\r\nexample\n")
            (repo / "link.css").symlink_to("ui.css")
            (repo / "large.css").write_bytes(b"x" * 2_000_001)
            (repo / "binary.vue").write_bytes(b"a\0")
            (repo / "other.html").write_bytes(b"\xff")
            viewer.git(repo, "add", ".")
            viewer.git(repo, "-c", "user.name=test", "-c", "user.email=test@localhost",
                       "-c", "commit.gpgsign=false", "commit", "-qm", "design sources")
            commit = viewer.git(repo, "rev-parse", "HEAD").decode().strip()
            steps = [dict(file=name, line=2, label=name, lane="UI", next="학습 순서") for name in sources]
            spec = dict(commit=commit, question="UI", steps=steps)
            _, lines = viewer.structure(repo, spec)
            self.assertEqual(lines, ["example"] * len(sources))
            config = repo / "route.json"
            for field, value, hint in [
                ("file", "/private/synthetic-marker.css", "relative"),
                ("file", "synthetic-marker/credentials.vue", "relative"),
                ("file", "missing-synthetic-marker.html", "commit"),
                ("file", ".git/config.yml", "relative"),
                ("file", "../ui.css", "relative"),
                ("file", ".env.json", "relative"),
                ("file", ".github/untracked.yml", "commit"),
                ("file", "link.css", "regular file"),
                ("file", "large.css", "2 MB"),
                ("file", "binary.vue", "UTF-8"),
                ("file", "other.html", "UTF-8"),
                ("line", 0, "line number"),
                ("lane", ["synthetic-marker"], "lane"),
            ]:
                with self.subTest(field=field, hint=hint):
                    bad_steps = [steps[0], dict(steps[1], **{field: value})]
                    config.write_text(json.dumps(dict(spec, steps=bad_steps)))
                    result = subprocess.run([sys.executable, viewer.HERE / "map.py", repo, config],
                                            capture_output=True, text=True, timeout=5)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("steps #2", result.stderr)
                    self.assertIn(hint, result.stderr)
                    for private in ("synthetic-marker", directory, "Traceback", "fatal:"):
                        self.assertNotIn(private, result.stderr)

    def test_two_worktrees_and_orca_disconnect(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            repo = root / "repo"
            repo.mkdir()
            git = lambda *args: viewer.git(repo, *args)
            git("init", "-q")
            (repo / "entry.py").write_text("import target\n")
            (repo / "target.py").write_text("value = 1\n")
            git("add", ".")
            git("-c", "user.name=test", "-c", "user.email=test@localhost",
                "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
            other = root / "other"
            git("worktree", "add", "-q", "--detach", other)
            steps = [dict(file=name+".py", line=1, label=name, lane="코드", next="import")
                     for name in ("entry", "target")]
            spec = dict(steps=steps, question="호출 경로", commit=git("rev-parse", "HEAD").decode().strip())
            graph, evidence = viewer.structure(repo, spec)
            (repo / "entry.py").write_text("# edit\n")
            (other / "target.py").write_text("# edit\n")
            (other / "private-name").touch()
            self.assertEqual(evidence[0], "import target")
            spaces = [dict(hostId="local", workspaceKind="git", repoId="a", path=str(p), displayName="내 작업" if p == repo else "검토 작업",
                           worktreeId=f"a::{p}") for p in (repo, other)]
            agent = dict(hostId="local", agent="claude", state="waiting",
                         worktreeId=spaces[0]["worktreeId"], orcaSessionId="orca_session_id:sample",
                         lastAssistantMessage="private-message")
            agents = [agent, dict(agent, agent="codex", state="done"),
                      dict(agent, worktreeId=f"bad::{repo}")]
            activity = viewer.Activity(repo, graph["nodes"])
            both_calls = Barrier(2)

            def orca_call(*args):
                if args[0] == "orchestration":
                    return dict(messages=[])
                both_calls.wait(timeout=1)
                return dict(worktrees=spaces) if args[0] == "worktree" else dict(agents=agents)

            with patch.object(viewer, "orca", side_effect=orca_call), \
                    patch.object(viewer, "changes", wraps=viewer.changes) as status:
                with ThreadPoolExecutor(max_workers=4) as pool:
                    snapshots = list(pool.map(lambda _: activity.snapshot(), range(4)))
                snap = snapshots[0]
                self.assertTrue(all(result is snap for result in snapshots))
                self.assertEqual(status.call_count, 2)
            first, second = snap["rows"]
            self.assertEqual([first["name"], second["name"]], ["내 작업", "검토 작업"])
            self.assertEqual([a["state"] for a in first["agents"]], ["waiting", "done"])
            self.assertEqual(second["agents"], [])
            self.assertEqual(first["git"], dict(nodes=[0], outside=0))
            self.assertEqual(second["git"], dict(nodes=[1], outside=1))
            for sensitive in (str(repo), "private-name", "private-message", "orca_session_id"):
                self.assertNotIn(sensitive, json.dumps(snap))
            activity.until = 0
            with patch.object(viewer, "orca", side_effect=OSError):
                lost = activity.snapshot()
            self.assertIsNone(lost["rows"][0]["agents"])
            self.assertEqual(lost["orcaAt"], snap["orcaAt"])
            self.assertEqual(lost["rows"][1]["git"], second["git"])

    def test_moves_link_by_marker_then_unique_worktree_and_keep_only_public_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            repo, other, foreign = [base / name for name in ("repo", "other", "foreign")]
            claude_home, codex_home = base / "claude", base / "codex"
            sid = "8d03b842-3e4d-4f98-a759-da3a9f004aa2"
            cwd_sid = "orca_session_id:cwd-worker"
            marker = f"Your Orca session ID is: orca_session_id:{sid}"
            spaces = [dict(hostId="local", workspaceKind="git", repoId="test", path=str(p),
                           worktreeId=f"test::{p}") for p in (repo, other)]
            agents = [
                dict(hostId="local", agent="claude", state="working", paneKey="private-pane",
                     worktreeId=spaces[0]["worktreeId"], orcaSessionId=sid),
                dict(hostId="local", agent="codex", state="working", paneKey="private-pane",
                     worktreeId=spaces[1]["worktreeId"], orcaSessionId=cwd_sid),
            ]
            now = datetime.now(timezone.utc)
            at = now.isoformat()
            fresh = now.strftime("%Y-%m-%dT%H:%M:%SZ")
            inbox = [dict(type="handoff", from_handle=f"orca_session_id:{sid}", to_handle="dispatch:ctx_x",
                          created_at=fresh, body="private-body", subject="private-subject"),
                     dict(type="worker_done", from_handle="structworker_x", sender_pane_key=f"structured-agent-session-{sid}:x",
                          created_at=fresh, body="private-body"),
                     dict(type="handoff", from_handle=f"orca_session_id:{sid}", created_at="2020-01-01T00:00:00Z"),
                     dict(type="ask", from_handle="orca_session_id:00000000-0000-0000-0000-000000000000", created_at=fresh)]
            project = claude_home / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(repo))
            project.mkdir(parents=True)
            transcript = project / "fixture.jsonl"
            read = dict(type="tool_use", id="read", name="Read", input=dict(file_path=str(repo / "mapped.py")))
            write = dict(type="tool_use", id="write", name="Write",
                         input=dict(file_path="mapped.py", content="private-content"))
            read_result = dict(type="tool_result", tool_use_id="read", content="private-output")
            write_result = dict(type="tool_result", tool_use_id="write")
            initial = [
                row("user", sessionId="transcript", cwd=str(repo), message=dict(content=marker)),
                claude("assistant", read, write), claude("user", read_result, write_result),
                row("future"),
            ]

            def write_log(path, lines):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("\n".join(json.dumps(dict(json.loads(line), timestamp=at))
                                          for line in lines) + "\n")

            write_log(transcript, initial)
            child = transcript.parent / transcript.stem / "subagents" / "agent-child.jsonl"
            write_log(child, [
                claude("assistant", dict(read, id="sub-read")),
                claude("user", dict(read_result, tool_use_id="sub-read")), row("future"),
            ])
            agents.append(dict(agents[0], orcaSessionId="orca_session_id:other-claude"))
            rollout = codex_home / "sessions" / "2026" / "12" / "05"
            write_log(rollout / "rollout-unique.jsonl", [
                row("session_meta", payload=dict(cwd=str(other))),
                codex("FileChange", id="change", status="completed", changes={
                    str(other / "mapped.py"): dict(type="update", unified_diff="private-diff"),
                    str(other / "dir" / "unmapped.py"): dict(type="add"),
                    str(other / "dir" / "my-credentials.py"): dict(type="add"),
                }),
                codex("CommandExecution", id="failure", exit_code=1, command="private-command",
                      parsed_cmd=[dict(type="read", path="mapped.py")]),
            ])
            write_log(rollout / "rollout-foreign.jsonl", [
                row("session_meta", payload=dict(cwd=str(foreign))),
                codex("FileChange", status="completed", changes={"mapped.py": dict(type="delete")}),
            ])
            write_log(rollout / "rollout-old.jsonl", [row("session_meta", payload=dict(cwd=str(other)))])
            then = (now - timedelta(minutes=11)).timestamp()
            os.utime(rollout / "rollout-old.jsonl", (then, then))

            with patch.object(viewer, "common_dir", return_value=b"repo"), \
                    patch.object(viewer, "worktrees", return_value=[repo, other]), \
                    patch.object(viewer, "changes", return_value={}), \
                    patch.object(viewer, "git", side_effect=lambda _, *args: (
                        b"mapped.py\0" if args[0] == "ls-files" else b"head"
                    )), \
                    patch.object(viewer, "orca", side_effect=lambda *args: (
                        dict(worktrees=spaces) if args[0] == "worktree" else
                        dict(messages=inbox) if args[0] == "orchestration" else dict(agents=agents)
                    )):
                activity = viewer.Activity(repo, [dict(file="mapped.py")],
                                           homes={"claude": claude_home, "codex": codex_home})
                snap = activity.snapshot()
                who, cwd_who = [hashlib.sha256(value.encode()).hexdigest()[:6] for value in (sid, cwd_sid)]
                self.assertEqual([(t["who"], t["type"]) for t in snap["talks"]], [(who, "handoff"), (who, "worker_done")])
                self.assertEqual(snap["unlinked"], 0)
                self.assertEqual(snap["logs"]["claude"]["unknown"], 2)
                self.assertEqual(snap["logs"]["codex"]["state"], "ok")
                self.assertIsNotNone(snap["logAt"])
                self.assertEqual([(m["who"], m["node"], m["op"], m["outside"]) for m in snap["moves"]], [
                    (who, 0, "read", None), (who, 0, "edit", None), (who, 0, "read", None),
                    (cwd_who, 0, "edit", None),
                    (cwd_who, None, "add", "unmapped.py"), (cwd_who, None, "fail", None),
                ])
                self.assertEqual(activity.snapshot(after=2)["moves"], snap["moves"][2:])
                for private in (str(base), sid, "orca_session_id", "private-", "rollout-", "fixture.jsonl", "credentials"):
                    self.assertNotIn(private, json.dumps(snap))
                replacement = transcript.with_suffix(".tmp")
                write_log(replacement, initial)
                replacement.replace(transcript)
                agents.append(dict(agents[1], orcaSessionId="orca_session_id:second"))
                activity.until = 0
                next_snap = activity.snapshot(after=snap["moves"][-1]["seq"])
                self.assertEqual(next_snap["moves"], [])
                self.assertEqual(next_snap["unlinked"], 1)
                self.assertEqual(next_snap["logs"]["codex"]["state"], "ok")
                activity.until = 0
                with patch("live.connection.time.time", return_value=now.timestamp() + 602):
                    stale = activity.snapshot()
                self.assertEqual(stale["logs"]["codex"]["state"], "stale")

    def test_first_read_after_late_link_reaches_back_past_large_rows(self):
        # Claude 기록은 첫 도구 호출 전후로 수백 KB가 붙는다. 세션이 늦게 연결돼 처음 읽을 때 파일 끝 256KiB만 보면 앞선 읽기를 놓친다
        from live.connection import LiveLogs
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            repo, home = base / "repo", base / "claude"
            sid = "8d03b842-3e4d-4f98-a759-da3a9f004aa2"
            project = home / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(repo))
            project.mkdir(parents=True)
            transcript = project / "late.jsonl"
            at = datetime.now(timezone.utc).isoformat()
            stamp = lambda line: json.dumps(dict(json.loads(line), timestamp=at))
            read = dict(type="tool_use", id="first", name="Read", input=dict(file_path=str(repo / "mapped.py")))
            lines = [row("user", sessionId="late", cwd=str(repo), message=dict(content=f"Your Orca session ID is: orca_session_id:{sid}")),
                     claude("assistant", read), claude("user", dict(type="tool_result", tool_use_id="first"))]
            transcript.write_text("\n".join(stamp(line) for line in lines) + "\n")
            logs = LiveLogs([dict(file="mapped.py")], lambda root: {"mapped.py"}, homes={"claude": home, "codex": base / "codex"})
            self.assertEqual(logs.scan({repo: []})["moves"], [])
            with transcript.open("a") as out:
                for _ in range(8):
                    out.write(stamp(row("attachment", content="x" * 64 * 1024)) + "\n")
            agent = dict(id="abc123", sid=sid, agent="claude")
            moves = logs.scan({repo: [agent]})["moves"]
            self.assertEqual([(m["who"], m["op"], m["node"]) for m in moves], [("abc123", "read", 0)])

    def test_session_without_orca_gets_its_own_alias(self):
        # 터미널에서 직접 연 claude -p처럼 Orca 표시가 없고 그 작업 공간에 Orca Claude도 없으면 별칭으로 보인다
        from live.connection import LiveLogs
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            repo, home = base / "repo", base / "claude"
            project = home / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(repo))
            project.mkdir(parents=True)
            at = datetime.now(timezone.utc).isoformat()
            stamp = lambda line: json.dumps(dict(json.loads(line), timestamp=at))
            read = dict(type="tool_use", id="first", name="Read", input=dict(file_path=str(repo / "mapped.py")))
            lines = [row("user", sessionId="solo", cwd=str(repo), message=dict(content="파일을 읽어 줘")),
                     claude("assistant", read), claude("user", dict(type="tool_result", tool_use_id="first"))]
            (project / "solo.jsonl").write_text("\n".join(stamp(line) for line in lines) + "\n")
            logs = LiveLogs([dict(file="mapped.py")], lambda root: {"mapped.py"}, homes={"claude": home, "codex": base / "codex"})
            moves = logs.scan({repo: []})["moves"]
            self.assertEqual([(len(m["who"]), m["agent"], m["op"], m["node"]) for m in moves], [(6, "claude", "read", 0)])
            self.assertNotIn("파일을 읽어", json.dumps(moves))
            codex_only = dict(id="abc123", sid="x", agent="codex")
            self.assertEqual(len(LiveLogs([dict(file="mapped.py")], lambda root: {"mapped.py"},
                                          homes={"claude": home, "codex": base / "codex"}).scan({repo: [codex_only]})["moves"]), 1)

    def test_replay_merges_overlapping_sessions_and_keeps_only_map_hits_without_text(self):
        # 재생 데이터: 겹친 세션들을 한 타임라인으로 합친다. 레포 밖 작업 폴더(문서 등)의 세션도 레포 파일 경로로 잇고,
        # 명령 글에 나온 지도 파일은 '실행'으로 센다. 멀리 떨어진 세션은 겹친 구간에 들지 않는다
        from live.replay import record
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            repo, docs, home = base / "repo", base / "docs", base / "claude"
            (repo / "src").mkdir(parents=True)
            (repo / "src" / "a.py").write_text("")
            now = datetime.now(timezone.utc)
            def session(name, cwd, calls, ago=100, into=home):
                at = lambda s: (now - timedelta(seconds=ago - s)).isoformat()
                lines = [json.dumps(dict(type="user", sessionId=name, cwd=str(cwd), timestamp=at(0), message=dict(content="비밀 요청")))]
                for i, (tool, field, value) in enumerate(calls):
                    use = dict(type="tool_use", id=f"t{i}", name=tool, input={field: value})
                    lines.append(json.dumps(dict(type="assistant", sessionId=name, timestamp=at(i + 1), message=dict(content=[use]))))
                    lines.append(json.dumps(dict(type="user", sessionId=name, timestamp=at(i + 1),
                                                 message=dict(content=[dict(type="tool_result", tool_use_id=f"t{i}", content="비밀 출력")]))))
                folder = into / "projects" / name
                folder.mkdir(parents=True)
                (folder / "s.jsonl").write_text("\n".join(lines) + "\n")
            session("busy", docs, [("Read", "file_path", str(repo / "src/a.py")),
                                    ("Bash", "command", f"cat {repo}/src/b.py && echo 비밀명령 /other/src/a.py src/a.py.bak"),
                                    ("Read", "file_path", str(docs / "note.md")),
                                    ("Skill", "skill", "design:work-map")])
            session("quiet", repo, [("Read", "file_path", "src/a.py")])
            session("old", repo, [("Read", "file_path", "src/a.py")] * 9, ago=3 * 86400)
            files = [dict(file="src/a.py"), dict(file="src/b.py"), dict(file="skills/work-map/SKILL.md")]
            out = record(repo, files, homes={"claude": home, "codex": base / "codex"})
            self.assertEqual(out["count"], 4)
            self.assertEqual([(a["agent"], a["place"], a["count"]) for a in out["agents"]], [("claude", "", 3), ("claude", "repo", 1)])
            self.assertEqual(sorted((op, node, k) for _, op, node, k in out["moves"]),
                             [("cmd", 1, 0), ("read", 0, 0), ("read", 0, 1), ("skill", 2, 0)])
            self.assertNotIn("비밀", json.dumps(out, ensure_ascii=False))
            self.assertNotIn(str(base), json.dumps(out, ensure_ascii=False))
            self.assertIsNone(record(repo, files, homes={"claude": base / "none", "codex": base / "none"}))
            # 레포 밖 작업 폴더 이름(docs)은 담지 않는다
            self.assertNotIn("docs", json.dumps(out))
            # 상한에서 잘리면 남은 사건으로 세션을 다시 센다
            import live.replay as replay_module
            with patch.object(replay_module, "LIMIT", 1):
                cut = record(repo, files, homes={"claude": home, "codex": base / "codex"})
            self.assertEqual([(a["place"], a["count"]) for a in cut["agents"]], [("", 1)])
            self.assertEqual([m[3] for m in cut["moves"]], [0])
            # 기록 파일이 최근에 바뀌었어도 기간 밖 사건은 고르지 않는다
            stale = base / "stale"
            session("stale", repo, [("Read", "file_path", "src/a.py")], ago=8 * 86400, into=stale)
            self.assertIsNone(record(repo, files, homes={"claude": stale, "codex": base / "codex"}))

    def test_log_health_distinguishes_missing_and_unreadable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            homes = {"claude": root / "claude", "codex": root / "codex"}
            with patch.object(viewer, "common_dir", return_value=b"repo"), \
                    patch.object(viewer, "worktrees", return_value=[]), \
                    patch.object(viewer, "changes", return_value={}), \
                    patch.object(viewer, "git", return_value=b"head"), \
                    patch.object(viewer, "sessions", return_value=({root: []}, {}, False)):
                activity = viewer.Activity(root, [], homes=homes)
                self.assertEqual(activity.snapshot()["logs"]["claude"]["state"], "none")
                rollout = homes["codex"] / "sessions" / "2026" / "12" / "05" / "rollout-directory.jsonl"
                rollout.mkdir(parents=True)
                activity.until = 0
                self.assertEqual(activity.snapshot()["logs"]["codex"]["state"], "unreadable")
                # 기록 폴더 자체가 막히면(권한) 기록 없음이 아니라 읽을 수 없음이다
                projects = homes["claude"] / "projects"
                projects.mkdir(parents=True)
                projects.chmod(0)
                try:
                    activity.until = 0
                    self.assertEqual(activity.snapshot()["logs"]["claude"]["state"], "unreadable")
                finally:
                    projects.chmod(0o700)


if __name__ == "__main__":
    unittest.main()
