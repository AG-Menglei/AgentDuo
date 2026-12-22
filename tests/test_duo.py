"""Offline integration tests; no account and no model usage."""
import http.client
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
import agents
import room
import duo
from exchange import Endpoint
from evidence import checks


class Integration(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        before = room.HOME, room.BASE
        self.addCleanup(setattr, room, "HOME", before[0])
        self.addCleanup(setattr, room, "BASE", before[1])
        room.HOME = Path(t.name)
        room.BASE = room.HOME / "tasks"
        self.work = room.HOME / "work"
        self.work.mkdir()
        self.ids = {k: str(uuid4()) for k in agents.NAMES}
        self.calls = []
        self.verdict = ["PASS\n复核通过"]

    def reply(self, key, session, edit, prompt, folder, stop):
        if any(k[0] == key for k in self.calls):
            self.assertEqual(session, self.ids[key])
        else:
            self.assertIsNone(session)
        self.calls.append((key, session, edit, prompt))
        if "独立验收" in prompt.splitlines()[0]:
            answer = self.verdict.pop(0)
        elif edit:
            (Path(folder) / "out.txt").write_bytes(b"hello\n")
            answer = "DUO_FILE: out.txt"
        else:
            answer = key + "_response_" + prompt.splitlines()[0].split(" · ")[-1]
        return self.ids[key], answer

    def test_exchange_and_followup(self):
        attachment = self.work / "附件.txt"
        attachment.write_bytes(("内容🚀\r\n" * 16000).encode())
        d = room.make_job("任务 A\r\n第二行", files=[attachment])
        worker = room.Discussion(d, self.reply)
        worker.run()
        self.assertEqual(d["status"], "done", d["detail"])
        self.assertEqual(len(self.calls), 8)
        self.assertTrue(all(not c[2] for c in self.calls))
        for key, _, _, prompt in self.calls[:2]:
            self.assertIn("任务 A\r\n第二行", prompt)
            self.assertIn(attachment.read_bytes().decode(), prompt)
            self.assertNotIn("_response_", prompt)
        for start, stage, prior in [(2, "交叉质疑", "独立提案"), (4, "回应质疑", "交叉质疑")]:
            for key, _, _, prompt in self.calls[start:start+2]:
                peer = "agy" if key == "codex" else "codex"
                self.assertIn(stage, prompt.splitlines()[0])
                self.assertEqual(prompt.count(peer + "_response_" + prior), 1)
                self.assertNotIn(peer + "_response_" + stage, prompt)
                self.assertNotIn(key + "_response_", prompt)
        self.assertIn("agy_response_回应质疑", self.calls[6][3])
        self.assertIn("codex_response_回应质疑", self.calls[7][3])
        self.assertIn("codex_response_综合交付", self.calls[7][3])
        self.assertEqual(room.read(d["id"])["sessions"],self.ids)
        self.assertEqual(room.listing()[0]["id"],d["id"])
        self.assertNotIn("exchanges",duo.get_state(d["id"]))
        self.assertEqual(len(duo.get_state(d["id"],True)["exchanges"]),8)
        d = room.make_job("继续",uid=d["id"])
        self.verdict = ["PASS"]
        room.Discussion(d,self.reply).run()
        self.assertEqual(d["status"],"done",d["detail"])
        self.assertEqual(len(self.calls),16)
        for key, _, _, prompt in self.calls[8:10]:
            self.assertIn("继续", prompt)
            self.assertEqual("复核通过" in prompt, key == "codex")
            self.assertNotIn("_response_", prompt)

    def test_reverse_and_revision(self):
        self.verdict = ["**REVISE:**\n修正", "`PASS`"]
        d = room.make_job("写出 out.txt", "agy","edit",self.work)
        room.Discussion(d,self.reply).run()
        self.assertEqual(d["status"],"done",d["detail"])
        self.assertEqual([c[0] for c in self.calls if c[2]],["agy","agy"])
        self.assertIn("68656c6c6f0a", self.calls[-1][3])
        self.assertEqual(len(self.calls),10)
        with self.assertRaises(ValueError):
            room.make_job("追加",uid=d["id"])

    def test_both_agents_overlap_in_each_read_only_phase(self):
        phases = ("独立提案", "交叉质疑", "回应质疑")
        gates = {stage: threading.Barrier(2, timeout=4) for stage in phases}
        d = room.make_job("测试并行", "codex", "edit", self.work)

        def reply(key, session, edit, prompt, folder, stop, notice, **settings):
            stage = prompt.splitlines()[0].split(" · ")[-1]
            current = room.read(d["id"])
            if stage in gates:
                self.assertFalse(edit)
                self.assertIn("并行中", current["detail"])
                self.assertEqual({x["who"] for x in current["exchanges"] if x["stage"] == stage},
                                 {"agy", "codex"})
                self.assertEqual(len(current["messages"]), 1 + 2 * phases.index(stage))
                if stage == "独立提案" and key == "agy":
                    notice("仅 Antigravity 的提示")
                # Neither provider can finish unless the other is running.
                gates[stage].wait()
            elif stage == "综合交付":
                self.assertTrue(edit)
                self.assertEqual(len(current["messages"]), 7)
            else:
                self.assertEqual(stage, "独立验收")
                self.assertFalse(edit)
                self.assertEqual(current["messages"][-1]["stage"], "综合交付")
            return self.reply(key, session, edit, prompt, folder, stop)

        with patch.object(room, "invoke", reply):
            room.Discussion(d).run()
        self.assertEqual(d["status"], "attention", d["detail"])
        self.assertEqual(len(self.calls), 8)
        for records in (d["exchanges"], d["messages"]):
            self.assertEqual([(m["who"], m["stage"]) for m in records if m.get("notice")],
                             [("agy", "独立提案")])
        for m in d["exchanges"]:
            self.assertEqual("仅 Antigravity 的提示" in m["prompt"],
                             m["stage"] == "交叉质疑" and m["who"] == "codex")

    def test_failed_pair_keeps_peer_reply_in_either_completion_order(self):
        for first in ("codex", "agy"):
            with self.subTest(first=first):
                d = room.make_job("失败与部分结果")
                persisted = threading.Event()
                snapshots = []
                save = room.save

                def observe(data, status, detail):
                    save(data, status, detail)
                    if status == "running" and "等待" in detail:
                        snapshots.append(room.read(data["id"]))
                        persisted.set()

                def reply(key, *args):
                    if key != first:
                        self.assertTrue(persisted.wait(4))
                    if key == "agy":
                        raise ValueError("提案无法完成")
                    return self.ids[key], "保留此回复"

                with patch.object(room, "save", observe):
                    room.Discussion(d, reply).run()
                self.assertEqual(len(snapshots), 1)
                partial = snapshots[0]
                self.assertEqual(partial["status"], "running")
                self.assertEqual([m["who"] for m in partial["exchanges"] if "finished" in m], [first])
                self.assertEqual(len(partial["messages"]), 2 if first == "codex" else 1)
                saved = room.read(d["id"])
                self.assertEqual(saved["status"], "failed")
                self.assertIn("Antigravity · 独立提案未完成", saved["detail"])
                self.assertEqual(saved["sessions"], {"codex": self.ids["codex"]})
                self.assertEqual(saved["cursor"], {"codex": 1})
                self.assertEqual(saved["messages"][-1]["text"], "保留此回复")
                self.assertEqual(len(saved["exchanges"]), 2)
                self.assertEqual(saved["exchanges"][1]["error"], "提案无法完成")

    def test_stop_reaches_both_pending_agents_and_releases_workspace(self):
        entered = threading.Barrier(3, timeout=4)
        stopped = {key: threading.Event() for key in agents.NAMES}

        def wait_for_stop(key, session, edit, prompt, folder, stop):
            entered.wait()
            if stop.wait(4):
                stopped[key].set()
            raise agents.Cancelled()

        d = room.make_job("停止", folder=self.work)
        worker = room.Discussion(d, wait_for_stop)
        thread = threading.Thread(target=worker.run)
        thread.start()
        try:
            entered.wait()
            with self.assertRaises(room.Busy):
                room.Discussion(room.make_job("另一个任务", folder=self.work))
        finally:
            worker.stop.set()
            thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertTrue(all(event.is_set() for event in stopped.values()))
        self.assertEqual(room.read(d["id"])["status"], "stopped")
        self.assertEqual(len(d["exchanges"]), 2)
        self.assertEqual(len(d["messages"]), 1)
        with room.lockfile(room.lockpath(d["folder"])):
            pass

    def test_unresolved(self):
        self.verdict = ["REVISE","REVISE"]
        d=room.make_job("A")
        room.Discussion(d,self.reply).run()
        self.assertEqual(d["status"],"attention")
        self.assertEqual(len(self.calls),10)

    def test_unverified_command_does_not_pass_silently(self):
        d = room.make_job("写出 out.txt", "agy", "edit", self.work)
        def blocked(*args):
            if args[2]:
                worker.notices[args[0]].append("测试命令未获准执行")
            return self.reply(*args)
        worker = room.Discussion(d, blocked)
        worker.run()
        self.assertEqual(d["status"], "attention")
        self.assertIn("测试命令未获准执行", self.calls[-1][3])
        self.assertIn("测试命令未获准执行", room.manuscript(d))
        self.assertEqual(d["exchanges"][-2]["response"],"DUO_FILE: out.txt")

    def test_lock_failure_and_cancel(self):
        d=room.make_job("A",folder=self.work)
        first = room.Discussion(d,self.reply)
        with self.assertRaises(ValueError):
            room.Discussion(room.make_job("B",folder=self.work),self.reply)
        first.stop.set()
        first.run()
        self.assertEqual(d["status"],"stopped")
        def fail(*args):
            raise ValueError("上游不可用")
        second=room.Discussion(d,fail)
        second.run()
        self.assertEqual(d["status"],"failed")
        self.assertIn("上游不可用",d["detail"])
        self.assertEqual(len(d["messages"]),1)

    def test_evidence_in_project_only(self):
        other = room.HOME / "other"
        other.write_text("private")
        (self.work / "outside").symlink_to(other)
        out=checks(self.work, "DUO_FILE: ../other\nDUO_FILE: outside", "outside")
        self.assertEqual(json.loads(out)["verifiedFiles"], [])

    def test_no_unauthenticated_relay(self):
        with Endpoint("Demo",str(uuid4()),lambda _: ("","")) as e:
            for path in ["/message:send","/.well-known/agent-card.json"]:
                conn=http.client.HTTPConnection(*e.address)
                conn.request("POST" if "send" in path else "GET", path)
                self.assertEqual(conn.getresponse().status,401)
                conn.close()
            with self.assertRaises(ValueError):
                e.request("/message:send",b'{"message":{"contextId":"other"}}')

    def test_incomplete_events(self):
        sid=self.ids["codex"]
        events=[{"type":"thread.started","thread_id":sid},
                {"type":"item.completed","item":{"type":"agent_message","text":"partial"}}]
        buf="\n".join(json.dumps(x) for x in events).encode()
        with self.assertRaises(ValueError):
            agents.parse("codex",buf,sid)
        with self.assertRaises(ValueError):
            agents.parse("codex",buf+b'\n{"type":"turn.completed"}',str(uuid4()))
        with self.assertRaises(ValueError):
            agents.parse("agy",b'{"event":"result","result":{"status":"ERROR"}}',None)

    def test_sample_read_only(self):
        self.assertTrue(room.read(room.SAMPLE)["sample"])
        with self.assertRaises(ValueError):
            room.make_job("继续",uid=room.SAMPLE)
        with self.assertRaises(ValueError):
            room.make_job("任务",mode="edit")


if __name__=="__main__":
    unittest.main()
