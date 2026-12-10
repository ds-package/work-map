import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import unittest

from live.claude import claude_moves
from live.codex import codex_moves
from live.paths import to_node
from live.sources import link_marker
from live.tail import Tail

AT = "2026-12-05T10:00:00Z"


def row(kind, **fields):
    return json.dumps(dict(type=kind, timestamp=AT, **fields))


def claude(kind, *blocks):
    return row(kind, sessionId="transcript", isSidechain=True, message=dict(content=blocks))


def codex(kind, **fields):
    return row("event_msg", payload=dict(type="item_completed", item=dict(type=kind, **fields)))


class TranscriptTest(unittest.TestCase):
    def test_tail_defers_partial_lines_and_restarts_on_replacement_or_truncation(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "log"
            path.write_bytes(b'a\nb')
            tail = Tail()
            self.assertEqual(tail.read(path)[0], [b'a'])
            with path.open("ab") as stream:
                stream.write(b'c\n')
            self.assertEqual(tail.read(path)[0], [b'bc'])
            path.write_bytes(b'x\n')
            self.assertEqual(tail.read(path)[0], [b'x'])
            replacement = path.with_suffix(".new")
            replacement.write_bytes(b'y\nz\n')
            replacement.replace(path)
            self.assertEqual(tail.read(path)[0], [b'y', b'z'])

    def test_twelve_large_logs_read_only_appended_bytes(self):
        with TemporaryDirectory() as tmp:
            paths = [Path(tmp) / str(i) for i in range(12)]
            tail = Tail()
            for path in paths:
                path.write_bytes(b'{}\n' * 3_499_999 + b'\n')
                self.assertLessEqual(len(tail.read(path)[0]), 256 * 1024 // 3 + 1)
                with path.open("ab") as stream:
                    stream.write(b'{"new":true}\n')
            start = perf_counter()
            for path in paths:
                self.assertEqual(tail.read(path)[0], [b'{"new":true}'])
            self.assertLess(perf_counter() - start, 0.05)

    def test_claude_pairs_results_across_batches_and_expires_pending_calls(self):
        def call(name, key, path):
            return dict(type="tool_use", id=name, name=name, input={key: path, "content": "private-content"})

        def result(name, **fields):
            return dict(type="tool_result", tool_use_id=name, content="private-output", **fields)

        pending = {}
        calls = claude("assistant", call("Read", "file_path", "src.py"),
                       call("Edit", "file_path", "src.py"),
                       call("Write", "file_path", "new.py"),
                       call("NotebookEdit", "notebook_path", "edit.ipynb"),
                       call("Grep", "path", "."), call("Glob", "path", "src.py"),
                       call("Bash", "command", "private-command"),
                       call("MultiEdit", "file_path", "src.py"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "src.py").touch()
            self.assertEqual(claude_moves([calls], pending, root=root, now=1), ([], 0))
            moves, unknown = claude_moves([
                claude("user", result("Read"), result("Edit", is_error=True), result("Write"),
                       result("NotebookEdit"), result("Grep"), result("Glob"), result("Bash")),
                claude("assistant", call("Task", "prompt", "not an operation")),
                *[row(kind) for kind in ("data-flow-records", "api-request", "session-owner", "ai-title", "mode")],
                '{"type":"future"}',
            ], pending, root=root, now=2)
            self.assertEqual(unknown, 1)
            self.assertEqual([(m["op"], m["path"]) for m in moves], [
                ("read", "src.py"), ("fail", "src.py"), ("add", "new.py"),
                ("edit", "edit.ipynb"), ("read", "src.py"), ("cmd", None),
            ])
            self.assertTrue(all(m["at"] == AT and m["src"] == "claude" for m in moves))
            self.assertNotIn("private-", json.dumps(moves))
            self.assertEqual(claude_moves([claude("user", result("MultiEdit"))], pending, now=32), ([], 0))
            self.assertFalse(pending)

    def test_codex_uses_structured_completed_tools_only(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "src.py").touch()
            moves, unknown = codex_moves([
                codex("CommandExecution", exit_code=0, command="private-command", cwd=tmp, parsed_cmd=[
                    dict(type="read", path="src.py"), dict(type="search", path="."),
                    dict(type="search", path="src.py"), dict(type="search"),
                    dict(type="list_files"), dict(type="unknown"),
                ]),
                codex("CommandExecution", exit_code=1, parsed_cmd=[dict(type="read", path="fail.py")]),
                codex("FileChange", status="completed", changes={
                    "new.py": dict(type="add", content="private-content"),
                    "src.py": dict(type="update", unified_diff="private-diff"),
                    "old.py": dict(type="delete"), "from.py": dict(type="update", move_path="to.py"),
                }),
                codex("FileChange", status="failed", changes={"bad.py": dict(type="add")}),
                row("token_usage_record"), row("world_state"),
                '{"type":"future"}',
            ], root=root)
            self.assertEqual(unknown, 1)
            self.assertEqual([(m["op"], m["path"]) for m in moves], [
                ("read", "src.py"), ("fail", "fail.py"),
                ("add", "new.py"), ("edit", "src.py"), ("del", "old.py"), ("edit", "to.py"),
            ])
            self.assertTrue(all(set(m) == {"key", "src", "at", "op", "path"} for m in moves))
            self.assertNotIn("private-", json.dumps(moves))

    def test_skill_calls_become_skill_places_from_both_providers(self):
        def call(key, skill):
            return dict(type="tool_use", id=key, name="Skill", input=dict(skill=skill, args="private-args"))

        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            pending = {}
            claude_moves([claude("assistant", call("a", "design:design-critique"), call("b", "work-map"),
                                 call("c", "../bad name"), call("d", None))], pending, root=root / "sub", now=1)
            moves, unknown = claude_moves([claude("user", *[dict(type="tool_result", tool_use_id=k, **e) for k, e in
                                                           (("a", {}), ("b", dict(is_error=True)))])],
                                          pending, root=root, now=2)
            self.assertEqual(unknown, 0)
            self.assertEqual([(m["op"], m["path"]) for m in moves],
                             [("skill", "skill:design-critique"), ("fail", "skill:work-map")])
            skill = root.parent / "skills" / "ux-copy" / "SKILL.md"
            moves, _ = codex_moves([
                codex("CommandExecution", exit_code=0, parsed_cmd=[dict(type="read", path=str(skill))]),
                codex("CommandExecution", exit_code=1, parsed_cmd=[dict(type="read", path=str(skill))]),
            ], root=root)
            # 레포 밖 SKILL.md 읽기는 파일 이동으로는 버리고 스킬 호출로만 남긴다
            self.assertEqual([(m["op"], m["path"]) for m in moves], [("skill", "skill:ux-copy")])
            self.assertNotIn("private-", json.dumps(moves))
            files = {"skill:ux-copy": 3}
            self.assertEqual(to_node("skill:ux-copy", root, files), {"node": 3})
            self.assertEqual(to_node("skill:tdd", root, files), {"outside": "skill:tdd"})

    def test_codex_resolves_relative_paths_when_command_cwd_is_unavailable(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "nested").mkdir()
            moves, _ = codex_moves([
                codex("CommandExecution", cwd="not-an-existing-directory", exit_code=0,
                      parsed_cmd=[dict(type="read", path="src.py")]),
                codex("CommandExecution", cwd="nested", exit_code=0,
                      parsed_cmd=[dict(type="read", path="src.py")]),
            ], root=root)
            self.assertEqual([move["path"] for move in moves], ["src.py", "nested/src.py"])

    def test_nodes_drop_outside_worktree_and_reduce_unmapped_paths_to_names(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            files = {"src.py": 0}
            self.assertEqual(to_node(str(root / "src.py"), root, files), {"node": 0})
            self.assertEqual(to_node("folder/other.py", root, files), {"outside": "other.py"})
            self.assertEqual(to_node("next.py", root, files), {"outside": "next.py", "near": 0})
            self.assertIsNone(to_node("../outside.py", root, files))
            (root / "link").symlink_to(root.parent)
            self.assertIsNone(to_node("link/outside.py", root, files))

    def test_first_read_judges_only_the_top_level_timestamp(self):
        # 행 안쪽(payload)의 오래된 시각이 최상위 시각보다 먼저 나와도, 최근 10분 안의 앞선 이동까지 거슬러 읽는다
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        recent, old = now.isoformat(), (now - timedelta(hours=1)).isoformat()
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "rollout.jsonl"
            first = json.dumps(dict(timestamp=recent, type="event_msg", payload=dict(type="first-read")))
            filler = [json.dumps(dict(payload=dict(timestamp=old, text="x" * 100 * 1024), timestamp=recent, type="response_item"))
                      for _ in range(5)]
            path.write_text("\n".join([first, *filler]) + "\n")
            lines, _ = Tail().read(path, since=now.timestamp() - 600)
            self.assertIn(first.encode(), lines)

    def test_tail_rechecks_line_boundary_and_skips_oversized_rows(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "log"
            path.write_bytes(b'old\n')
            tail = Tail()
            self.assertEqual(tail.read(path), ([b'old'], 0))
            path.write_bytes(b'new-value\n' + b'x' * (1024 * 1024 + 1) + b'\nlast\n')
            self.assertEqual(tail.read(path), ([b'new-value', b'last'], 1))

    def test_marker_chooses_own_id_and_ignores_tool_output(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "log"
            first = claude("user", dict(type="text", text=(
                "Coordinator: orca_session_id:parent\nYour Orca session ID is: orca_session_id:worker"
            )))
            path.write_text(first + "\n")
            self.assertEqual(link_marker(path), "orca_session_id:worker")
            path.write_text(claude("user", dict(type="tool_result", content="orca_session_id:example")) + "\n")
            self.assertIsNone(link_marker(path))

    def test_codex_marker_after_long_instructions_and_injected_agents_message(self):
        # 실제 Codex 기록: 첫 줄의 지시문이 150KB를 넘고, 첫 user 메시지는 Codex가 넣은 AGENTS.md 안내다
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "log"
            lines = [row("session_meta", payload=dict(cwd=tmp, base_instructions="x" * 200_000)),
                     codex("UserMessage", content=[dict(type="text", text="# AGENTS.md instructions for /repo\n\n<INSTRUCTIONS>orca_session_id:other</INSTRUCTIONS>")]),
                     codex("UserMessage", content=[dict(type="text", text="Your Orca session ID is: orca_session_id:worker\n일을 하세요")])]
            path.write_text("\n".join(lines) + "\n")
            self.assertEqual(link_marker(path), "orca_session_id:worker")
