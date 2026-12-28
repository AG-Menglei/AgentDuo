"""Exercise access switches without running any model-generated commands."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import agents
import duo
import room
from live import CodexStream, Preview


class Modes(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.work = self.home / "project"
        self.work.mkdir()
        local = patch.multiple(room, HOME=self.home, BASE=self.home / "tasks")
        local.start()
        self.addCleanup(local.stop)
        self.ids = {k: str(uuid4()) for k in agents.NAMES}
        self.calls = []

    def reply(self, key, sid, edit, prompt, folder, stop, **options):
        self.calls.append((key, sid, edit, options.get("full", False), prompt))
        return self.ids[key], "PASS"

    def execute(self, **opts):
        job = room.make_job("检查", **opts)
        with patch.object(room, "invoke", self.reply):
            room.Discussion(job, live=Preview()).run()
        self.assertEqual(job["status"], "done", job["detail"])
        return job

    def test_permissions_apply_to_current_turn_only(self):
        for key in agents.NAMES:
            self.calls.clear()
            first = self.execute(chair=key, mode="discuss", participants=[key])
            uid = first["id"]
            # Pre-1.3 histories didn't store the mode on individual user messages.
            first["messages"][0].pop("mode")
            room.save(first, "done", "完成")
            with self.assertRaisesRegex(ValueError, "工作目录"):
                room.make_job("继续", uid=uid, chair=key, mode="edit")
            self.execute(uid=uid, chair=key, mode="full")
            self.execute(uid=uid, chair=key, mode="edit", folders=[self.work])
            last = self.execute(uid=uid, chair=key, mode="discuss")
            self.assertEqual([c[1] for c in self.calls], [None]+[self.ids[key]]*3)
            self.assertEqual([c[2:4] for c in self.calls], [(False,False),(True,True),(True,False),(False,False)])
            self.assertIn("完全访问", self.calls[1][4])
            self.assertNotIn("不允许运行终端命令", self.calls[1][4])
            self.assertIn("本阶段只读", self.calls[3][4])
            self.assertEqual([m["mode"] for m in last["messages"] if m["who"]=="user"],
                             ["discuss","full","edit","discuss"])
            self.assertEqual(room.read(uid)["mode"], "discuss")
            self.assertIn("完全访问", room.manuscript(last))

    def test_full_for_both_agents_in_every_phase_and_solo(self):
        job = self.execute(chair="agy", mode="full", folder=self.work)
        self.assertEqual(len(self.calls), 8)
        self.assertEqual([c[0] for c in self.calls if c[3]], ["agy", "codex"]*4)
        self.assertTrue(all(x["mode"]=="full" for x in job["exchanges"]))
        self.assertIn("独立读取的文件证据", self.calls[-1][4])
        self.execute(uid=job["id"], chair="agy", mode="full", participants=["codex"])
        self.assertEqual(self.calls[-1][2:4], (True,True))
        self.assertIn("完全访问", self.calls[-1][4])
        self.execute(uid=job["id"], chair="agy", mode="discuss", participants=["codex"])
        self.assertEqual(self.calls[-1][2:4], (False,False))

    def test_codex_execution_and_read_only_objections(self):
        job = room.make_job("部署到测试环境", mode="full", folder=self.work)
        self.assertEqual(job["schedule"], "review")
        stages = []
        def reply(key, sid, edit, prompt, folder, stop, **options):
            stage = prompt.splitlines()[0].split(" · ")[-1]
            stages.append((key, stage))
            self.assertEqual(sid, self.ids[key] if len(stages) > 2 else None)
            if key == "agy":
                self.assertFalse(edit or options.get("full"))
                self.assertIsNone(options["review"])
                self.assertIn("本阶段不允许运行终端命令", prompt)
                cmd, _ = agents.arguments(key, sid, edit, prompt)
                self.assertIn("--sandbox", cmd)
                self.assertNotIn("--dangerously-skip-permissions", cmd)
                deny = json.loads(cmd[cmd.index("--settings")+1])["permissions"]["deny"]
                self.assertTrue({"command(*)", "write_file(*)", "mcp(*)"}.issubset(deny))
            else:
                self.assertTrue(edit and options["full"])
                self.assertNotIn("不要运行线上操作", prompt)
                self.assertIn("执行线上操作和部署", prompt)
            if stage == "只读质疑":
                self.assertIn("部署到测试环境", prompt)
                self.assertIn("方案证据", prompt)
                return self.ids[key], "缺少版本校验"
            if stage == "执行交付":
                self.assertIn("缺少版本校验", prompt)
                (self.work / "out.txt").write_text("demo")
                return self.ids[key], "DUO_FILE: out.txt"
            if stage == "独立验收":
                if len(stages) == 4:
                    self.assertIn('"file": "out.txt"', prompt)
                    return self.ids[key], "REVISE\n核实版本"
                self.assertIn("已核实", prompt)
                return self.ids[key], "PASS"
            if stage == "修订交付":
                self.assertIn("核实版本", prompt)
                return self.ids[key], "已核实"
            return self.ids[key], "方案证据"

        with patch.object(room, "invoke", reply), patch.object(agents, "executable", return_value="mock"):
            room.Discussion(job, live=Preview()).run()
        self.assertEqual(job["status"], "done", job["detail"])
        self.assertEqual(stages, [("codex", "执行计划"), ("agy", "只读质疑"), ("codex", "执行交付"),
                                  ("agy", "独立验收"), ("codex", "修订交付"), ("agy", "独立验收")])
        self.assertEqual([x["mode"] for x in job["exchanges"]], ["full", "discuss"] * 3)
        self.assertIn("Antigravity 只读复核", room.manuscript(job, export=True))
        self.assertEqual(room.make_job("继续", uid=job["id"])["schedule"], "review")

    def test_review_preserves_original_chair_and_never_promotes_the_reviewer(self):
        old = self.execute(chair="agy", mode="full", folder=self.work, participants=["agy"])
        self.calls.clear()
        job = self.execute(uid=old["id"], chair="agy", participants=["codex", "agy"],
                           schedule="review", mode="edit", share_history=True)
        self.assertEqual([(k, w, f) for k, _, w, f, _ in self.calls],
                         [("codex", False, False), ("agy", False, False),
                          ("codex", True, False), ("agy", False, False)])
        self.assertEqual(self.calls[1][1], self.ids["agy"])
        self.assertFalse(room.pending_history(job, "codex"))
        self.calls.clear()
        self.execute(uid=old["id"], chair="agy", mode="discuss")
        self.assertTrue(all(not c[2] and not c[3] for c in self.calls))
        with self.assertRaises(ValueError):
            room.make_job("单聊", schedule="review", participants=["agy"])
        for executor in ("unknown", "", ["agy", "codex"]):
            with self.assertRaises(ValueError):
                room.make_job("错误角色", schedule="review", executor=executor)
        with self.assertRaises(ValueError):
            room.make_job("错误模式", schedule="serial", executor="codex")

    def test_review_with_a_third_agent_and_one_revision(self):
        # Synthetic adapter. The non-executor must never receive the other reviewer's vote.
        team = {"third": "审查员"}
        votes = []
        def reply(key, sid, edit, prompt, folder, stop):
            stage = prompt.splitlines()[0].split(" · ")[-1]
            self.assertEqual(edit, key == "third")
            self.assertIn("本轮仅 审查员 负责执行", prompt)
            if stage == "只读质疑":
                self.assertIn("先核对配置", prompt)
                self.assertNotIn("第一位的意见", prompt)
                return key, "第一位的意见" if key == "codex" else "第二位的意见"
            if stage in ("执行交付", "修订交付"):
                if stage == "执行交付":
                    self.assertIn("第一位的意见", prompt)
                    self.assertIn("第二位的意见", prompt)
                (self.work / "artifact.txt").write_text("tested")
                return key, "DUO_FILE: artifact.txt"
            if stage == "独立验收":
                self.assertIn('"file": "artifact.txt"', prompt)
                self.assertNotIn("评审投票", prompt)
                votes.append(key)
                return key, ("REVISE" if len(votes) == 2 else "PASS") + "\n评审投票"
            return key, "先核对配置"
        with patch.dict(room.NAMES, team), patch.dict(room.LABEL, team):
            job = room.make_job("验证", mode="full", folder=self.work, executor="third", models={}, efforts={})
            room.Discussion(job, provider=reply).run()
            self.assertEqual(job["status"], "done", job["detail"])
            self.assertEqual(votes, ["codex", "agy"] * 2)
            self.assertEqual(len(job["exchanges"]), 9)
            self.assertIn("审查员 执行", room.manuscript(job, export=True))
            with self.assertRaises(ValueError):
                room.make_job("未参与", executor="third", participants=["codex", "agy"])

    def test_critique_failure_stops_before_execution(self):
        def fail(key, sid, edit, prompt, folder, stop, **opts):
            self.calls.append(key)
            if key == "agy":
                raise ValueError("复核不可用")
            return self.ids[key], "计划"
        job = room.make_job("部署", mode="full", schedule="review")
        room.Discussion(job, provider=fail).run()
        self.assertEqual(job["status"], "failed")
        self.assertEqual(self.calls, ["codex", "agy"])

    def test_serial_operations_and_handoff(self):
        path = self.work / "change.txt"
        seen = []
        guard = threading.Lock()
        def reply(key, sid, edit, prompt, folder, stop, **options):
            self.assertTrue(guard.acquire(blocking=False), "overlapping writers")
            try:
                stage = prompt.splitlines()[0].split(" · ")[-1]
                old = path.read_text() if path.exists() else ""
                self.assertEqual(old, "".join(seen))
                self.assertTrue(edit and options["full"])
                self.assertIn("完全访问", prompt)
                self.assertNotIn("本阶段不允许运行终端命令", prompt)
                self.assertNotIn("仅处理本轮所选工作目录", prompt)
                if stage=="独立提案" and key=="agy":
                    self.assertNotIn("codex 独立提案",prompt)
                if stage=="回应质疑" and key=="agy":
                    self.assertIn("codex 回应质疑",prompt)
                if stage=="综合交付":
                    self.assertIn("agy 回应质疑",prompt)
                seen.append(key)
                path.write_text(old+key)
                return self.ids[key], "PASS" if stage=="独立验收" else key+" "+stage
            finally:
                guard.release()
        d = room.make_job("更新同一个文件", mode="full", folder=self.work, schedule="serial")
        with patch.object(room, "invoke", reply):
            room.Discussion(d, live=Preview()).run()
        self.assertEqual(d["status"],"done",d["detail"])
        self.assertEqual(seen,["codex","agy"]*4)
        self.assertEqual(path.read_text(),"codexagy"*4)
        self.assertTrue(all(r["schedule"]=="serial" for r in d["exchanges"]))
        self.assertEqual(room.make_job("下轮",uid=d["id"])["schedule"],"serial")

    def test_parallel_does_not_downgrade_or_hide_files_from_agy(self):
        gates = {stage: threading.Barrier(2, timeout=4) for stage in ("独立提案","交叉质疑","回应质疑")}
        def reply(key, sid, edit, prompt, folder, stop, **options):
            stage = prompt.splitlines()[0].split(" · ")[-1]
            self.assertTrue(edit and options["full"])
            if stage in gates:
                self.assertIn("并行分析", prompt)
                gates[stage].wait()
            if key=="agy":
                self.assertIn("~/Desktop/",prompt)
                self.assertNotIn("不允许运行终端命令",prompt)
                self.assertNotIn("仅处理本轮所选工作目录",prompt)
            return self.reply(key,sid,edit,prompt,folder,stop,**options)
        d = room.make_job("分析 Desktop/截屏示例", mode="full", folder=self.work, schedule="parallel")
        with patch.object(room, "invoke", reply):
            room.Discussion(d, live=Preview()).run()
        self.assertEqual(d["status"],"done",d["detail"])
        self.assertEqual([r["schedule"] for r in d["exchanges"]],["parallel"]*6+["serial"]*2)
        self.assertEqual(room.make_job("继续",uid=d["id"])["schedule"],"parallel")
        self.assertEqual(room.make_job("改动",uid=d["id"],schedule="serial")["schedule"],"serial")
        with self.assertRaisesRegex(ValueError, "并行或串行"):
            room.make_job("测试",schedule="auto")

    def test_serial_does_not_start_a_second_agent_after_stop_or_failure(self):
        for outcome in ("stopped","failed"):
            calls = []
            def first(key, sid, edit, prompt, folder, stop):
                calls.append(key)
                if outcome=="stopped":
                    stop.set()
                    raise agents.Cancelled()
                raise ValueError("first writer failed")
            d = room.make_job("修改",mode="full",schedule="serial")
            room.Discussion(d, first).run()
            self.assertEqual(d["status"],outcome)
            self.assertEqual(calls,["codex"])
            self.assertEqual(len(d["exchanges"]),1)

    def test_bridge_confirmation_grants_one_conversation(self):
        frames = []
        completed = threading.Event()
        class Runner(room.Discussion):
            def run(self):
                try:
                    super().run()
                finally:
                    completed.set()
        def requests():
            base = dict(op="start", mode="full", chair="codex", body="检查", live=True, participants=["codex"])
            for invalid in (False, "true", 1, None):
                yield json.dumps(dict(base, confirmFull=invalid))
                self.assertEqual(frames[-1]["type"], "error")
                self.assertIn("确认", frames[-1]["message"])
                self.assertFalse(self.calls)
            yield json.dumps(dict(base, confirmFull=True))
            self.assertTrue(completed.wait(4))
            uid = frames[-1]["task"]["id"]
            self.assertEqual(room.read(uid)["fullAccessAgents"], ["codex"])
            yield json.dumps(dict(base, id=uid, version=room.read(uid)["updated"], participants=["codex", "agy"]))
            self.assertEqual(frames[-1]["type"], "error")
            self.assertIn("确认",frames[-1]["message"])
            for mode in ("full", "discuss"):
                completed.clear()
                yield json.dumps(dict(base, id=uid, version=room.read(uid)["updated"], mode=mode))
                self.assertTrue(completed.wait(4))
            yield json.dumps(dict(base, id=uid, version=room.read(uid)["updated"]))
            self.assertEqual(frames[-1]["type"], "error")
            self.assertEqual(room.read(uid)["mode"], "discuss")
            self.assertNotIn("fullAccessAgents",room.read(uid))
            yield json.dumps(base)
            self.assertEqual(frames[-1]["type"], "error")
        with patch.object(room, "invoke", self.reply), patch.object(duo, "Discussion", Runner), \
             patch.object(duo, "emit", frames.append), patch.object(sys, "stdin", requests()), patch("os.chdir"):
            duo.bridge()
        self.assertEqual([c[3] for c in self.calls], [True,True,False])

    def test_codex_reapplies_sandbox_on_resume(self):
        sid = self.ids["codex"]
        for full, edit, sandbox, expected, policy in (
            (True,True,"danger-full-access","dangerFullAccess","never"),
            (False,True,"workspace-write","workspaceWrite","on-request"),
            (False,False,"read-only","readOnly","never")):
            reader = CodexStream(sid, edit, "prompt", self.work, "", "", lambda *a: None,
                                 review=self.fail, full=full)
            opening = reader.feed(dict(id=1, result={}))
            params = json.loads(opening.splitlines()[-1])["params"]
            self.assertEqual((params["sandbox"],params["approvalPolicy"]), (sandbox,policy))
            info = dict(thread={"id":sid}, sandbox={"type":expected}, approvalPolicy=policy)
            start = json.loads(reader.feed(dict(id=2, result=info)))["params"]
            if edit:
                self.assertEqual(start["sandboxPolicy"]["type"], expected)
                self.assertEqual(start["approvalPolicy"],policy)
            else:
                self.assertNotIn("dangerFullAccess", str(start))
        with self.assertRaises(ValueError):
            CodexStream(sid, False, "prompt", self.work, "", "", self.fail, full=True)
        reader = CodexStream(sid, True, "prompt", self.work, "", "", self.fail, full=True)
        reader.feed(dict(id=1, result={}))
        with self.assertRaisesRegex(ValueError, "权限"):
            reader.feed(dict(id=2, result=dict(thread={"id":sid}, sandbox={"type":"workspaceWrite"})))

    def test_cli_switches_are_per_process(self):
        with patch.object(agents, "executable", return_value="mock"):
            for key in agents.NAMES:
                with self.assertRaises(ValueError):
                    agents.arguments(key, None, False, "test", full=True)
                cmd, _ = agents.arguments(key, self.ids[key], True, "test", extras=[str(self.work)], full=True)
                if key=="codex":
                    self.assertIn("danger-full-access",cmd)
                    self.assertIn('approval_policy="never"',cmd)
                else:
                    self.assertIn("--dangerously-skip-permissions",cmd)
                    self.assertNotIn("--sandbox",cmd)
                    self.assertNotIn("--mode",cmd)
                    self.assertIn("--add-dir",cmd)
                    self.assertEqual(json.loads(cmd[cmd.index("--settings")+1]),
                                     {"agentMode":"","enableTerminalSandbox":False})
                for edit in (False,True):
                    restricted, _ = agents.arguments(key,self.ids[key],edit,"test")
                    self.assertIn("--sandbox",restricted)
                    self.assertNotIn("--dangerously-skip-permissions",restricted)
                    self.assertNotIn("danger-full-access",restricted)

    def test_agy_stream_resumes_without_leaking_full_access(self):
        mock = self.home / "mock-agy"
        mock.write_text("#!" + sys.executable + "\n" + r'''
import json, sys
opts = sys.argv[1:]
assert "acp" not in opts and "--disable-slash-commands" in opts
sid = opts[opts.index("--conversation")+1]
settings = json.loads(opts[opts.index("--settings")+1])
question = json.loads(sys.stdin.readline())["message"]["content"]
if question == "full":
    assert "--dangerously-skip-permissions" in opts
    assert not settings["enableTerminalSandbox"] and "--sandbox" not in opts
else:
    assert "--dangerously-skip-permissions" not in opts and "--sandbox" in opts
    assert "command(*)" in settings["permissions"]["deny"]
assert opts[opts.index("--model")+1] == "gemini-4-neon-high"
print(json.dumps(dict(event="result",result=dict(status="SUCCESS",conversation_id=sid,response=question))))
''')
        mock.chmod(0o700)
        with patch.object(agents, "executable", return_value=str(mock)):
            for mode in ("full", "discuss"):
                result = agents.invoke("agy", self.ids["agy"], mode=="full", mode, self.work,
                                       threading.Event(), model="gemini-4-neon", effort="high",
                                       progress=lambda *args: None, review=self.fail, full=mode=="full")
                self.assertEqual(result, (self.ids["agy"],mode))
