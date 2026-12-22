"""Project scopes, two native approval protocols and the desktop JSON bridge."""
from concurrent.futures import Future
from functools import partial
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
from evidence import checks
from live import CodexStream, Preview


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.roots = [str(self.root / p) for p in ("main", "第二个 根", "aux")]
        for p in self.roots:
            Path(p).mkdir()
        paths = patch.multiple(room, HOME=self.root, BASE=self.root / "tasks")
        paths.start()
        self.addCleanup(paths.stop)
        self.sid = str(uuid4())

    def finish(self, data):
        run = room.Discussion(data, lambda *args: (self.sid, "ok"))
        run.run()
        self.assertEqual(data["status"], "done")

    def test_legacy_index_and_scratch(self):
        for paths in ([], self.roots[:1]):
            d = room.make_job("测试", participants=["codex"], folders=paths)
            self.finish(d)
            for filename in ["state.json", "summary.json"]:
                file = room.directory(d["id"]) / filename
                body = json.loads(file.read_bytes())
                body.pop("folders")
                body.pop("knownFolders")
                file.write_text(json.dumps(body))
            self.assertEqual(room.listing()[0]["folders"], paths)
            self.assertEqual(room.read(d["id"])["folders"], paths)

    def test_switch_extras_and_lock_all(self):
        paths = self.roots
        d = room.make_job("测试", mode="edit", participants=["codex"], folders=paths+[paths[0]])
        self.assertEqual(d["folders"], paths)
        run = room.Discussion(d, lambda *args: (self.sid, "ok"))
        try:
            for name in paths:
                job = room.make_job("冲突", folder=name)
                with self.assertRaises(room.Busy):
                    room.Discussion(job)
                self.assertFalse(room.directory(job["id"]).exists())
        finally:
            run.run()
        for name in paths:
            self.assertIn(name, d["exchanges"][0]["prompt"])
        opts = {"uid": d["id"], "mode": "edit"}
        self.assertEqual(room.make_job("继续", **opts)["folders"], paths)
        for bad in (paths[1:], [], "not a list", [paths[0], "/nonexistent-project-abc"]):
            with self.assertRaises(ValueError):
                room.make_job("错误选择", folders=bad, **opts)
        nxt = room.make_job("取消勾选", folders=paths[:1], **opts)
        self.finish(nxt)
        row = room.listing()[0]
        self.assertEqual(row["folders"], paths[:1])
        self.assertEqual(row["knownFolders"], paths)
        self.assertNotIn(paths[1], nxt["exchanges"][-1]["prompt"])
        self.assertEqual(nxt["messages"][0]["folders"], paths)

    def test_file_scope(self):
        main, extra, other = self.roots
        path = Path(extra) / "review.md"
        path.write_text("first\nsecond")
        outside = Path(other) / "unselected"
        outside.write_text("secret")
        alias = Path(extra) / "link"
        alias.symlink_to(outside)
        receipt = checks(main, f"DUO_FILE: {path}\nDUO_FILE: {outside}\nDUO_FILE: {alias}", "", [extra])
        self.assertEqual([r["file"] for r in json.loads(receipt)["verifiedFiles"]], [str(path)])
        preview = duo.preview_lines(main, str(path), 1, 2, [extra])
        self.assertEqual(preview["lines"], ["first", "second"])
        self.assertEqual(duo.linked_file(main, preview["path"], [extra]), path)
        for name in (alias, outside):
            with self.assertRaises(ValueError):
                duo.preview_lines(main, str(name), 1, 1, [extra])
        with self.assertRaises(ValueError):
            duo.preview_lines(main, str(path), 1, 1)

    def test_cli_extra_roots(self):
        with patch.object(agents, "executable", return_value="mock"):
            for agent, edit in (("codex", True), ("agy", False), ("agy", True)):
                cmd, _ = agents.arguments(agent, self.sid, edit, "body", extras=self.roots[1:])
                self.assertEqual([cmd[i+1] for i, f in enumerate(cmd) if f == "--add-dir"], self.roots[1:])

    def test_codex_request_scope_and_policy(self):
        preview = Preview()
        preview.begin({"codex": {"stage": "直接回答", "time": 1}})
        for editable in (False, True):
            reader = CodexStream(None, editable, "prompt", self.roots[0], "", "", lambda *args: None,
                                 partial(preview.request, "codex"), self.roots[1:])
            thread = json.loads(reader.feed({"id": 1, "result": {}}).splitlines()[-1])["params"]
            self.assertEqual(thread["approvalPolicy"], "on-request" if editable else "never")
            result = {"thread": {"id": self.sid}, "sandbox": {"type": "workspaceWrite" if editable else "readOnly"}}
            turn = json.loads(reader.feed({"id": 2, "result": result}))["params"]
            if editable:
                self.assertEqual(turn["approvalsReviewer"], "user")
                self.assertEqual(turn["sandboxPolicy"]["writableRoots"], self.roots[1:])
                self.assertFalse(turn["sandboxPolicy"]["networkAccess"])
            else:
                self.assertNotIn("sandboxPolicy", turn)
            reader.feed({"id": 3, "result": {"turn": {"id": "turn"}}})
            p = dict(threadId=self.sid, turnId="turn", command="printf hello", cwd=self.roots[1])
            def ask(**kw):
                return reader.feed(dict(id=18, method="item/commandExecution/requestApproval", params={**p, **kw}))
            for wrong in (dict(threadId="other"), dict(turnId="other"), dict(command=""), dict(kind="writeStdin"),
                          dict(availableDecisions=["acceptForSession"]), dict(networkApprovalContext={"host":"example"})):
                self.assertEqual(json.loads(ask(**wrong))["result"]["decision"], "decline")
            self.assertFalse(preview.awaiting())
            if not editable:
                self.assertEqual(json.loads(ask())["result"]["decision"], "decline")
                continue
            ask()
            stale = preview.snapshot()["approvals"][0]["token"]
            reader.feed(dict(method="serverRequest/resolved", params=dict(threadId=self.sid, requestId=18)))
            self.assertFalse(preview.awaiting())
            self.assertEqual(list(reader.answers()), [])
            with self.assertRaises(ValueError):
                preview.answer(stale, True)
            for allow in (True, False):
                self.assertIsNone(ask())
                self.assertEqual(list(reader.answers()), [])
                pending = preview.snapshot()["approvals"][0]
                self.assertEqual(pending["command"], "printf hello")
                self.assertEqual(pending["cwd"], self.roots[1])
                with self.assertRaises(ValueError):
                    preview.answer(pending["token"], "false")
                preview.answer(pending["token"], allow)
                with self.assertRaises(ValueError):
                    preview.answer(pending["token"], True)
                self.assertEqual(json.loads(next(reader.answers())),
                                 {"id":18, "result":{"decision":"accept" if allow else "decline"}})

    def test_acp_stream_and_approval(self):
        script = self.root / "mock-agy"
        script.write_text("#!"+sys.executable+"\n"+r'''
import json, sys, os
assert "acp" in sys.argv and "--sandbox" in sys.argv
assert "mcp(*)" in sys.argv[sys.argv.index("--settings")+1]
def req(method=None):
    event=json.loads(sys.stdin.readline())
    if method: assert event["method"]==method
    return event
def emit(**values):
    print(json.dumps(dict(jsonrpc="2.0", **values)), flush=True)
def respond(method,result):
    q=req(method)
    emit(id=q["id"],result=result)
    return q["params"]
respond("initialize",{"agentCapabilities":{"sessionCapabilities":{"resume":{},"additionalDirectories":{}}}})
q=respond("session/resume",{})
assert q["mcpServers"]==[] and len(q["additionalDirectories"])==2
sid=q["sessionId"]
assert respond("session/set_model",{})["modelId"]=="gemini-4-neon-high"
assert respond("session/set_mode",{})["modeId"]=="accept-edits"
q=req("session/prompt")
def update(**details):
    emit(method="session/update",params={"sessionId":sid,"update":details})
update(sessionUpdate="agent_thought_chunk",content=dict(type="text",text="private"))
for index,kind in enumerate(["execute","execute","fetch"]):
    update(sessionUpdate="tool_call",toolCallId=str(index),kind=kind,
           rawInput=dict(CommandLine="echo example",Cwd=os.getcwd()))
    emit(id=100+index,method="session/request_permission",params=dict(sessionId=sid,
         toolCall={"toolCallId":str(index)},options=[dict(kind=k,optionId="id-"+k) for k in
            ["allow_always","reject_always","allow_once","reject_once"]]))
    sys.stderr.write("a"*150000)
    sys.stderr.flush()
    answer=req()
    assert answer["id"]==100+index
    assert answer["result"]["outcome"]==dict(outcome="selected",optionId="id-allow_once" if index==0 else "id-reject_once")
for text in ("最终","回答"):
    update(sessionUpdate="agent_message_chunk",content=dict(type="text",text=text))
emit(id=q["id"],result={"stopReason":"end_turn"})
''')
        script.chmod(0o700)
        received, updates, notices = [], [], []
        def decide(command, cwd, reason):
            received.append((command, cwd))
            future = Future()
            future.set_result(len(received) == 1)
            return future
        with patch.object(agents, "executable", return_value=str(script)):
            res = agents.invoke("agy", self.sid, True, "测试", self.roots[0], threading.Event(),
                                notice=notices.append, model="gemini-4-neon", effort="high",
                                progress=lambda *args: updates.append(args), review=decide, extras=self.roots[1:])
        self.assertEqual(received, [("echo example", self.roots[0])]*2)
        self.assertNotIn("private", str(updates))
        self.assertEqual(res, (self.sid, "最终回答"))
        self.assertTrue(notices)

    def test_bridge_approval_lifetime(self):
        for decision in (True, False, None):
            with self.subTest(decision=decision):
                self.bridge_case(decision)

    def bridge_case(self, decision):
        ready, done = threading.Event(), threading.Event()
        frames, answers = [], []
        class Runner(room.Discussion):
            def run(self):
                try:
                    super().run()
                finally:
                    done.set()
        def mock(who, sid, edit, prompt, folder, stop, review, **kwargs):
            future = review("test-command", folder, "验证")
            ready.set()
            for _ in range(100):
                if stop.wait(.03):
                    raise agents.Cancelled()
                if future.done():
                    answers.append(future.result())
                    return self.sid, "完成"
            raise TimeoutError()
        def requests():
            yield json.dumps(dict(op="start", chair="codex", body="测试", mode="edit", participants=["codex"],
                                  folders=self.roots, live=True))
            uid = frames[-1]["task"]["id"]
            self.assertTrue(ready.wait(3))
            yield json.dumps(dict(op="get"))
            self.assertEqual(frames[-1]["awaiting"], uid)
            yield json.dumps(dict(op="get", id=uid))
            req = frames[-1]["task"]["live"]["approvals"][0]
            for bad in (dict(id="wrong"), dict(token="stale"), dict(allow="false")):
                payload = dict(op="approve", id=uid, token=req["token"], allow=True)
                yield json.dumps({**payload, **bad})
                self.assertEqual(frames[-1]["type"], "error")
            if decision is None:
                yield json.dumps(dict(op="stop", id=uid))
            else:
                yield json.dumps(dict(op="approve", id=uid, token=req["token"], allow=decision))
            self.assertTrue(done.wait(4))
            yield json.dumps(dict(op="approve", id=uid, token=req["token"], allow=True))
            self.assertEqual(frames[-1]["type"], "error")
            saved = room.load(uid)
            self.assertNotIn("test-command", str(saved))
            self.assertEqual(saved["status"], "stopped" if decision is None else "done")
        with patch.object(room, "invoke", mock), patch.object(duo, "Discussion", Runner), \
              patch.object(duo, "emit", frames.append), patch.object(sys, "stdin", requests()), patch("os.chdir"):
            duo.bridge()
        self.assertEqual(answers, [] if decision is None else [decision])
