"""Per-turn routing and transcript visibility, without real CLI calls."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import duo
import room


class Participants(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        paths = patch.multiple(room, HOME=self.home, BASE=self.home / "tasks")
        paths.start()
        self.addCleanup(paths.stop)
        self.calls = []
        self.sids = {k: str(uuid4()) for k in room.NAMES}

    def respond(self, who, sid, edit, prompt, folder, stop, **options):
        self.calls.append((who, sid, edit, prompt, options))
        text = "PASS" if "独立验收" in prompt.splitlines()[0] else who + "-answer"
        return self.sids[who], text

    def execute(self, text, **options):
        data = room.make_job(text, **options)
        room.Discussion(data, self.respond).run()
        self.assertEqual(data["status"], "done", data["detail"])
        return data

    def test_solo_one_call_no_relay_then_resume(self):
        for who in room.NAMES:
            self.calls.clear()
            with patch.object(room, "Endpoint", side_effect=AssertionError("unexpected relay")):
                d = self.execute("第一问", participants=[who])
                self.assertEqual(d["chair"], who)
                self.assertEqual(d["sessions"], {who: self.sids[who]})
                self.assertEqual(len(self.calls), 1)
                self.assertEqual(self.calls[0][:3], (who, None, False))
                self.assertNotIn("独立提案", self.calls[0][3])
                self.assertNotIn("验收", self.calls[0][3])
                d = self.execute("第二问", uid=d["id"], chair=who)
            self.assertEqual(len(self.calls), 2)
            self.assertEqual(self.calls[1][:3], (who, self.sids[who], False))
            self.assertNotIn("第一问", self.calls[1][3])
            self.assertIn("第二问", self.calls[1][3])
            self.assertEqual([x["stage"] for x in d["exchanges"]], ["直接回答"] * 2)
            self.assertEqual(d["messages"][-1]["text"], who + "-answer")
            self.assertIn("直接回答", room.manuscript(d))

    def test_unselected_history_and_attachment_opt_in_once(self):
        file = self.home / "notes.txt"
        file.write_text("单聊附件")
        d = self.execute("仅问甲", participants=["codex"], files=[file])
        uid = d["id"]
        self.assertEqual(duo.get_state(uid)["pendingHistory"], ["agy"])
        self.execute("仅问乙", uid=uid, participants=["agy"])
        self.assertNotIn("仅问甲", self.calls[-1][3])
        self.assertNotIn("单聊附件", self.calls[-1][3])
        self.assertNotIn("codex-answer", self.calls[-1][3])
        self.execute("补发", uid=uid, share_history=True)
        for part in ("仅问甲", "单聊附件", "codex-answer"):
            self.assertEqual(self.calls[-1][3].count(part), 1)
        self.assertEqual(duo.get_state(uid)["pendingHistory"], ["codex"])
        self.execute("再发", uid=uid, share_history=True)
        self.assertNotIn("仅问甲", self.calls[-1][3])
        self.assertNotIn("单聊附件", self.calls[-1][3])

    def test_switch_between_duo_and_solo_with_legacy_task(self):
        old = self.execute("原任务")
        uid = old["id"]
        del old["participants"]
        old["messages"][0].pop("participants")
        room.save(old, "done", "已完成")
        self.assertEqual(duo.get_state(uid)["pendingHistory"], [])
        self.execute("临时单问", uid=uid, participants=["codex"])
        self.assertEqual(len(self.calls), 9)
        self.assertEqual(self.calls[-1][:2], ("codex", self.sids["codex"]))
        self.execute("重新合作", uid=uid, participants=["codex", "agy"])
        self.assertEqual(len(self.calls), 17)
        for who, sid, _, prompt, _ in self.calls[9:]:
            self.assertEqual(sid, self.sids[who])
            self.assertNotIn("临时单问", prompt)
        self.execute("分享", uid=uid, share_history=True)
        self.assertEqual(len(self.calls), 25)
        matching = [c[0] for c in self.calls[17:] if "临时单问" in c[3]]
        self.assertEqual(matching, ["agy"])

    def test_preserve_writer_and_handle_warning(self):
        d = self.execute("编辑", mode="edit", folder=self.home, participants=["agy"])
        self.assertTrue(self.calls[-1][2])
        d = self.execute("只问另一方", uid=d["id"], chair="agy", mode="edit", participants=["codex"])
        self.assertFalse(self.calls[-1][2])
        self.assertIn("只读", self.calls[-1][3])
        d = room.make_job("继续编辑", uid=d["id"], chair="agy", mode="edit", participants=["agy"])
        def denied(*args, **kw):
            kw["notice"]("无法验证")
            return self.respond(*args, **kw)
        with patch.object(room, "invoke", denied):
            room.Discussion(d).run()
        self.assertEqual(d["status"], "attention")
        self.assertEqual(d["messages"][-1]["notice"], "无法验证")
        self.assertEqual([call[2] for call in self.calls], [True, False, True])

    def test_failure_and_cancel_do_not_trigger_fallback(self):
        d = room.make_job("任务", participants=["agy"])
        with patch.object(room, "invoke", side_effect=ValueError("EOF")) as invoke:
            room.Discussion(d).run()
            self.assertEqual(invoke.call_count, 1)
            self.assertEqual(d["status"], "failed")
            self.assertIn("EOF", d["detail"])
            d = room.make_job("重试", uid=d["id"], chair="agy")
            worker = room.Discussion(d)
            worker.stop.set()
            worker.run()
            self.assertEqual(d["status"], "stopped")
            self.assertEqual(invoke.call_count, 1)

    def test_reject_bad_participants_and_ignore_inactive_catalog(self):
        for invalid in ([], ["other"], ["codex", "codex"], "codex", [{}], 1):
            with self.assertRaisesRegex(ValueError, "参与者"):
                room.make_job("问题", participants=invalid)
        with self.assertRaises(ValueError):
            room.make_job("问题", share_history="false")
        d = room.make_job("问题", participants=["codex"], models={"agy":"old"}, efforts={"agy":"high"})
        duo.check_efforts(d, {"agy":{"old":{"efforts":["low"]}}}, {})

    def test_desktop_bridge_single_model_and_effort(self):
        done = threading.Event()
        class Runner(room.Discussion):
            def run(self):
                super().run()
                done.set()
        def requests():
            yield json.dumps(dict(op="start", body="提问", chair="codex", mode="discuss",
                                  participants=["agy"], models={"agy":"neon"}, efforts={"agy":"high"}))
            self.assertTrue(done.wait(5))
        cache = {"agy":{"neon":{"efforts":["high"]}}}
        def check(data, _, previous):
            duo_check(data, cache, previous)
        duo_check = duo.check_efforts
        with patch.object(sys,"stdin",requests()), patch.object(os,"chdir"), \
                patch.object(duo,"emit") as emit, patch.object(duo,"Discussion",Runner), \
                patch.object(duo,"check_efforts",check), patch.object(room,"invoke",self.respond):
            duo.bridge()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][0], "agy")
        self.assertEqual(self.calls[0][4]["model"], "neon")
        self.assertEqual(self.calls[0][4]["effort"], "high")
        data = room.load(emit.call_args.args[0]["task"]["id"])
        self.assertEqual(data["participants"], ["agy"])
        self.assertEqual(data["messages"][-1]["model"], "neon")

    def test_cli_selection_persists_until_changed(self):
        def run(*args):
            source = io.TextIOWrapper(io.BytesIO("提问".encode()))
            with patch.object(sys,"argv",["duo","run",*args]), patch.object(sys,"stdin",source), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                    patch.object(room,"invoke",self.respond):
                duo.cli()
        run("--participants", "agy")
        uid = room.listing()[0]["id"]
        run("--continue-id", uid)
        run("--continue-id", uid, "--participants", "codex", "--share-history")
        self.assertEqual([c[0] for c in self.calls], ["agy", "agy", "codex"])
        self.assertIn("agy-answer", self.calls[-1][3])


if __name__ == "__main__":
    unittest.main()
