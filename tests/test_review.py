"""Regressions for the local adapters, persistent job state and desktop bridge."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import agents
import duo
import room
from evidence import checks


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.folder = self.home / "project"
        self.folder.mkdir()
        patches = patch.multiple(room, HOME=self.home, BASE=self.home / "tasks")
        patches.start()
        self.addCleanup(patches.stop)

    def test_markdown_file_links_are_scoped_to_task(self):
        local = self.folder / "示例 1.py"
        local.write_text("print(1)")
        other = self.home / "other"
        other.write_text("outside")
        (self.folder / "symlink").symlink_to(other)
        self.assertEqual(duo.linked_file(self.folder, local.name), local.resolve())
        self.assertEqual(duo.linked_file(self.folder, str(local)), local.resolve())
        for name in ("../other", str(other), "symlink", "missing", "", None):
            with self.assertRaises(ValueError):
                duo.linked_file(self.folder, name)
            with self.assertRaises(ValueError):
                duo.preview_lines(self.folder, name, 1, 1)

    def test_markdown_export_only_includes_saved_messages(self):
        attachment = self.folder / "输入.txt"
        attachment.write_text("附件原文✨")
        job = room.make_job("评估 A/B: 示例.md", folder=self.folder, files=[attachment])
        runner = room.Discussion(job)
        self.addCleanup(runner.lock.close)
        job["sessions"]["codex"] = str(uuid4())
        job["exchanges"].append(dict(prompt="内部提示", error="CLI 日志"))
        job["activities"] = {"key": ["工具详情"]}
        answer = "**建议**\n\n```python\nprint('你好')\n```\n\n[链接](https://example.com)"
        for who, stage, text in [("codex", "独立提案", answer), ("agy", "独立验收", "PASS"),
                                 ("user", "追问", "再检查一次")]:
            job["messages"].append(dict(who=who, stage=stage, text=text, time=job["updated"]))
        room.save(job, "running", "内部状态")
        original = room.directory(job["id"]) / "conversation.md"
        before = original.read_bytes()
        target = self.home / "untrusted.md"
        request = dict(op="exportMarkdown", id=job["id"], path=str(target), text="伪造内容")
        with patch.object(sys, "stdin", [json.dumps(request)]), patch.object(os, "chdir"), \
                patch.object(duo, "emit") as send:
            duo.bridge()
        send.assert_called_once()
        export = send.call_args.args[0]
        self.assertEqual(export["type"], "markdownExport")
        self.assertEqual(export["filename"], "评估 A-B- 示例.md")
        body = export["text"]
        self.assertIn("仍在运行", body)
        self.assertIn("附件原文✨", body)
        self.assertIn(answer, body)
        self.assertLess(body.index("## Codex · 独立提案"), body.index("## Antigravity · 独立验收"))
        self.assertLess(body.index("PASS"), body.index("## 你 · 追问"))
        for private in [job["id"], job["sessions"]["codex"], str(self.folder), "内部提示",
                        "CLI 日志", "工具详情", "内部状态", "伪造内容"]:
            self.assertNotIn(private, body)
        self.assertFalse(target.exists())
        self.assertEqual(original.read_bytes(), before)

    def test_markdown_export_of_legacy_sample_and_safe_filename(self):
        sample = duo.markdown_export(room.SAMPLE)
        self.assertIn("## 你 · 任务", sample["text"])
        self.assertNotIn(room.SAMPLE, sample["text"])
        for title in ("../:////", ".md", "测试🍎" * 40):
            with patch.object(duo, "read", return_value=dict(title=title, status="done", messages=[])):
                name = duo.markdown_export(room.SAMPLE)["filename"]
            self.assertTrue(name.endswith(".md") and not name.startswith("."))
            self.assertNotRegex(name, r"[:/]")
            self.assertLessEqual(len(name.encode()), 183)

    def test_missing_export_returns_error_without_opening_a_panel(self):
        request = json.dumps(dict(op="exportMarkdown", id=str(uuid4())))
        with patch.object(sys, "stdin", [request]), patch.object(os, "chdir"), \
                patch.object(duo, "emit") as send:
            duo.bridge()
        send.assert_called_once()
        self.assertEqual(send.call_args.args[0]["type"], "exportResult")
        self.assertIn("找不到", send.call_args.args[0]["error"])

    def test_preview_reads_current_plain_text_and_context(self):
        local = self.folder / "测试 #1.md"
        local.write_bytes(("\r\n".join(str(n) for n in range(1, 41))).encode())
        result = duo.preview_lines(self.folder, str(local), 3, 27)
        self.assertEqual(result["path"], local.name)
        self.assertEqual(result["first"], 1)
        self.assertEqual(result["lines"], list(map(str,range(1,31))))
        result = duo.preview_lines(self.folder, local.name, 15, 15)
        self.assertEqual(result["first"], 12)
        self.assertEqual(result["lines"][3], "15")
        self.assertIn("notice", duo.preview_lines(self.folder, local.name, 70, 70))
        for start, end in [(0,1),(20,19),(None,3),(True,2),(1,2**32)]:
            with self.assertRaises(ValueError):
                duo.preview_lines(self.folder, local.name, start, end)
        local.write_bytes(b"\0binary")
        self.assertIn("notice", duo.preview_lines(self.folder, local.name, 1, 1))

    def test_old_job_is_repaired_while_new_job_owns_workspace(self):
        a = room.make_job("A", folder=self.folder)
        runner = room.Discussion(a)
        runner.lock.close()  # Simulate death without saving a final status.
        b = room.make_job("B", folder=self.folder)
        live = room.Discussion(b)
        self.addCleanup(live.lock.close)
        status = {row["id"]: row["status"] for row in room.listing()}
        self.assertEqual(status, {a["id"]: "stopped", b["id"]: "running"})
        self.assertEqual(room.load(a["id"])["status"], "stopped")
        self.assertEqual(room.read(b["id"])["status"], "running")
        path = room.directory(a["id"])
        self.assertIn("已中断", (path / "conversation.md").read_text())
        self.assertEqual(json.loads((path / "summary.json").read_text())["status"], "stopped")
        self.assertNotIn("messages", room.listing()[0])
        with self.assertRaises(room.Busy):
            room.Discussion(room.make_job("C", folder=self.folder))
        self.assertEqual(len(list(room.BASE.iterdir())), 2)

    def test_recovery_rechecks_state_and_does_not_clobber_a_final_save(self):
        d = room.make_job("A")
        runner = room.Discussion(d)
        stale = room.load(d["id"])
        self.assertTrue(Path(d["folder"]).is_dir())
        room.save(d, "done", "完成")
        runner.lock.close()
        self.assertEqual(room.recover(stale)["status"], "done")
        self.assertEqual(room.load(d["id"])["status"], "done")

    def test_cli_continue_inherits_and_rejects_conflicting_flags(self):
        d = room.make_job("A", "agy", "edit", self.folder)
        runner = room.Discussion(d)
        room.save(d, "done", "完成")
        runner.lock.close()
        argv = ["duo", "run", "--continue-id", d["id"]]
        def go(*options):
            source = io.TextIOWrapper(io.BytesIO("继续".encode()))
            with patch.object(sys, "argv", argv+list(options)), patch.object(sys, "stdin", source), \
                    patch.object(duo, "Discussion") as discussion, \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                duo.cli()
                return discussion.call_args.args[0]
        resumed = go()
        self.assertEqual((resumed["chair"], resumed["mode"], resumed["folder"]),
                         ("agy", "edit", d["folder"]))
        with self.assertRaisesRegex(ValueError, "不能更换主持人"):
            go("--lead", "codex")
        with self.assertRaisesRegex(ValueError, "工作目录"):
            go("--folder", str(self.home))

    def test_removed_selection_returns_id_even_if_last_poll_was_empty(self):
        d = room.make_job("A")
        runner = room.Discussion(d)
        room.save(d, "done", "完成")
        runner.lock.close()
        uid = d["id"]
        def requests():
            yield json.dumps({"op": "get", "id": uid})
            (room.directory(uid) / "state.json").unlink()
            yield json.dumps({"op": "poll", "id": uid})
            yield json.dumps({"op": "get", "id": None})
            yield json.dumps({"op": "poll", "id": uid})
        output = io.StringIO()
        with patch.object(sys, "stdin", requests()), patch.object(os, "chdir"), contextlib.redirect_stdout(output):
            duo.bridge()
        records = [json.loads(row) for row in output.getvalue().splitlines()]
        self.assertEqual(records[0]["task"]["id"], uid)
        for idx in (1,3):
            self.assertEqual(records[idx]["removed"],uid)
            self.assertIsNone(records[idx]["task"])
            self.assertFalse(records[idx]["rows"])

    def test_attachment_validation_is_all_or_nothing(self):
        p = self.folder / "附件"
        for data in (b"%PDF-1.5\n", b"x\x00y", "汉字".encode("gbk"), b"\x89PNG\n"):
            p.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "附件.*UTF-8"):
                room.make_job("A", files=[p])
        p.write_bytes(b"1234\r\n")
        with patch.object(room, "ATTACHMENT_LIMIT", 6):
            self.assertTrue(room.attachments([p]).endswith("1234\r\n"))
            with self.assertRaisesRegex(ValueError, "未发送"):
                room.make_job("A", files=[p,p])
        self.assertFalse(list(room.BASE.iterdir()))

    def test_marked_verdict_and_ambiguous_result(self):
        for line in ("**PASS**", "`pass`", "### PASS。", " PASS! "):
            self.assertEqual(room.decision(line+"\n理由"), "PASS")
        for line in ("REVISE:", "**REVISE:**", "- `REVISE`："):
            self.assertEqual(room.decision(line), "REVISE")
        for line in ("PASS or REVISE", "NOT PASS", "", "PASS: tests failed", "PASSING"):
            self.assertIsNone(room.decision(line))

    def test_only_nominated_regular_files_inside_worktree(self):
        child = self.folder / "Source"
        child.mkdir()
        file = child / "file name.txt"
        file.write_bytes(b"abc\n")
        (self.folder / "shortcut").symlink_to(child)
        (self.folder / "other").symlink_to(self.home)
        (self.home / "outside").write_bytes(b"not public")
        for line in ("- DUO_FILE: `Source/file name.txt`", "**DUO_FILE:** Source/file name.txt",
                     "1. `DUO_FILE: Source/file name.txt`", "DUO_FILE：Source/file name.txt"):
            result = json.loads(checks(self.folder, line, ""))
            self.assertEqual(result["verifiedFiles"][0]["bytes"],4)
        result = checks(self.folder, "DUO_FILE: shortcut/file name.txt\nDUO_FILE: other/outside\n"
                        "DUO_FILE: ../outside\nDUO_FILE: /etc/hosts", "")
        self.assertFalse(json.loads(result)["verifiedFiles"])
        alt = "source/FILE NAME.txt"
        result = json.loads(checks(self.folder, "DUO_FILE: "+alt, ""))
        self.assertEqual(bool(result["verifiedFiles"]), (self.folder / alt).exists())

    def test_permissions_stay_scoped(self):
        with patch.object(agents,"executable",return_value="agy"):
            for edit in (True,False):
                cmd, _ = agents.arguments("agy", None, edit, "x")
                settings = json.loads(cmd[cmd.index("--settings")+1])
                denied = settings["permissions"]["deny"]
                self.assertIn("--sandbox",cmd)
                self.assertNotIn("auto",cmd)
                self.assertIn("mcp(*)", denied)
                self.assertIn("read_url(*)", denied)
                if edit:
                    self.assertEqual(cmd[cmd.index("--mode")+1],"accept-edits")
                else:
                    self.assertEqual(settings["agentMode"],"")
                    self.assertTrue({"command(*)","write_file(*)"}.issubset(denied))

    def test_noise_is_ignored_but_failure_is_not(self):
        sid=str(uuid4())
        noise=b'update available\n{"truncated"\n[]\n42\n\xff\n'
        codex=[{"type":"thread.started","thread_id":sid},
               {"type":"item.completed","item":{"type":"agent_message","text":"OK"}},
               {"type":"turn.completed"}]
        agy=[{"event":"result","result":{"conversation_id":sid,"status":"SUCCESS","response":"OK"}}]
        for key, events in (("agy",agy),("codex",codex)):
            output=noise+b"\n".join(json.dumps(e).encode() for e in events)
            self.assertEqual(agents.decode_run(key,sid,0,output,b""),(sid,"OK"))
            for data in (output,noise,b""):
                with self.assertRaisesRegex(ValueError, r"退出码 9\nreal reason"):
                    agents.decode_run(key,sid,9,data,b"real reason")
            with self.assertRaisesRegex(ValueError,"missing service"):
                agents.decode_run(key,sid,3,b"missing service",b"")
            with self.assertRaises(ValueError):
                agents.decode_run(key,sid,0,noise,b"")

    def test_zero_exit_permission_denied(self):
        sid = str(uuid4())
        warnings = []
        tool = {"event":"step_update", "step_update":{"tool_name":"run_command",
                "tool_info":{"error":{"message":"permission check failed for command xyz"}}}}
        entry = {"event":"result","result":{"conversation_id":sid,"status":"SUCCESS","response":"OK"}}
        output = (json.dumps(tool)+"\n"+json.dumps(entry)).encode()
        self.assertEqual(agents.decode_run("agy",sid,0,output,b"",warnings.append),(sid,"OK"))
        self.assertIn("未获准",warnings[0])
        with self.assertRaisesRegex(ValueError,"未获准"):
            agents.decode_run("agy",sid,0,b"",b'tool required "command", auto-denied')
        failure = {"event": "result", "result": {"status": "ERROR", "error": "ReadFile declined"}}
        output = (json.dumps(tool)+"\n"+json.dumps(failure)).encode()
        with self.assertRaisesRegex(ValueError, r"ReadFile declined\nAntigravity 未获准"):
            agents.decode_run("agy", sid, 0, output, b"")

    def test_unavailable_is_distinct_from_logged_out(self):
        with patch.object(agents,"executable",return_value="agy"), patch.object(subprocess,"run") as run:
            for rc, expected in ((0,"ready"),(1,"login"),(2,"unavailable")):
                run.return_value.returncode = rc
                self.assertEqual(agents.health("agy"),expected)
            run.side_effect = subprocess.TimeoutExpired("agy",25)
            self.assertEqual(agents.health("agy"),"unavailable")
