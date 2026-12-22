"""Offline CLI streams, partial records and desktop progress."""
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
from live import CodexStream, NativeEvents, Preview


class LiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.sid = str(uuid4())
        self.stop = threading.Event()
        self.updates = []

    def record(self, status, text=None):
        self.updates.append((status, text))

    def run_cli(self, key, code, progress=None):
        script = self.folder / "mock-cli"
        script.write_text("#!" + sys.executable + "\nimport json,sys,time,os\n" + code)
        script.chmod(0o700)
        with patch.object(agents, "executable", return_value=str(script)):
            return agents.invoke(key, self.sid, False, "测" * 150000, self.folder, self.stop,
                                 model="demo", effort="high", progress=progress or self.record)

    def test_agy_fragmented_utf8_before_exit_while_draining_stderr(self):
        code = r'''
sys.stderr.write("d"*180000)
sys.stderr.flush()
assert len(json.loads(sys.stdin.readline())["message"]["content"])==150000
for chunk in ["文件","已确认"]:
 line=json.dumps({"event":"step_update","step_update":{"step_type":"agent_response","step_index":1,"text_delta":chunk}},ensure_ascii=False).encode()+b"\n"
 split=line.index(chunk.encode())+1
 os.write(1,line[:split])
 time.sleep(.02)
 os.write(1,line[split:])
for _ in range(120):
 if os.path.exists("seen"): break
 time.sleep(.02)
else: sys.exit(4)
print(json.dumps({"event":"result","result":{"status":"SUCCESS","conversation_id":sys.argv[-1],"response":"最终结果"}}))
'''
        def collect(status, text=None):
            self.record(status, text)
            if text == "文件已确认":
                (self.folder / "seen").touch()
        self.assertEqual(self.run_cli("agy", code, collect), (self.sid, "最终结果"))
        self.assertIn(("正在回复", "文件"), self.updates)

    def test_cancel_partial_without_newline(self):
        def cancel(status, text=None):
            self.stop.set()
        with self.assertRaises(agents.Cancelled):
            self.run_cli("agy", """print('{"event":"init"}',flush=True)
os.write(1,b'{"incomplete":')
time.sleep(15)""", cancel)

    def test_codex_resume_and_authoritative_final(self):
        code = r'''
def req(): return json.loads(sys.stdin.readline())
def send(**kw): print(json.dumps(kw),flush=True)
assert req()["method"]=="initialize"
send(id=1,result={})
assert req()["method"]=="initialized"
q=req()
assert q["method"]=="thread/resume"
p=q["params"];sid=p["threadId"]
assert p["sandbox"]=="read-only" and p["approvalPolicy"]=="never" and p["model"]=="demo"
send(id=2,result={"thread":{"id":sid},"sandbox":{"type":"readOnly"}})
start=req()["params"]
assert start["effort"]=="high" and len(start["input"][0]["text"])==150000
send(id=3,result={"turn":{"id":"t"}})
def notify(name,**kw): send(method="item/"+name,params=dict(threadId=sid,turnId="t",**kw))
notify("reasoning/textDelta",delta="private")
notify("commandExecution/outputDelta",delta="private")
notify("started",item={"type":"commandExecution","command":"private"})
notify("agentMessage/delta",itemId="1",delta="第一")
notify("agentMessage/delta",itemId="1",delta="段")
notify("completed",item={"type":"agentMessage","phase":"commentary","text":"进展"})
notify("agentMessage/delta",itemId="2",delta="第二段")
notify("completed",item={"type":"agentMessage","phase":"final_answer","text":"最终结果"})
send(method="turn/completed",params={"threadId":sid,"turn":{"id":"t","status":"completed","items":[]}})
'''
        self.assertEqual(self.run_cli("codex", code), (self.sid, "最终结果"))
        self.assertNotIn("private", str(self.updates))
        self.assertIn(("正在回复", "第一段"), self.updates)
        self.assertIn(("正在回复", "第二段"), self.updates)

    def test_no_replay_after_turn_started(self):
        code = r'''
open("calls","a").write(sys.argv[1]+"\n")
json.loads(sys.stdin.readline())
print('{"id":1,"result":{}}',flush=True)
sys.stdin.readline()
sid=json.loads(sys.stdin.readline())["params"]["threadId"]
print(json.dumps({"id":2,"result":{"thread":{"id":sid},"sandbox":{"type":"readOnly"}}}),flush=True)
assert json.loads(sys.stdin.readline())["method"]=="turn/start"
'''
        with self.assertRaisesRegex(ValueError,"未重复提交"):
            self.run_cli("codex",code)
        self.assertEqual((self.folder/"calls").read_text(),"app-server\n")

    def test_fallback_before_turn(self):
        code = r'''
if sys.argv[1]=="app-server": sys.exit(1)
assert sys.argv[1]=="exec"
sys.stdin.read()
print(json.dumps({"type":"thread.started","thread_id":sys.argv[-2]}))
print(json.dumps({"type":"item.completed","item":{"type":"agent_message","phase":"final_answer","text":"答复"}}))
print('{"type":"turn.completed"}')
'''
        self.assertEqual(self.run_cli("codex",code),(self.sid,"答复"))
        self.assertIn(("正在回复","答复"),self.updates)

    def test_scope_privacy_and_bounded_preview(self):
        buf = Preview()
        buf.begin({k:dict(stage="提案", time=1, prompt="private") for k in agents.NAMES})
        reader = NativeEvents("agy",lambda *args:buf.update("agy",*args))
        reader.feed({"event":"step_update","step_update":{"step_type":"thinking","text_delta":"private"}})
        reader.feed({"event":"step_update","step_update":{"step_type":"tool","tool_name":"run_command","tool_info":{"raw":"private"}}})
        rpc=CodexStream(self.sid,False,"prompt",self.folder,"","",self.record)
        rpc.sid, rpc.turn=self.sid,"turn"
        rpc.feed({"method":"item/agentMessage/delta","params":{"threadId":"other","turnId":"turn","delta":"private"}})
        self.assertFalse(self.updates)
        buf.update("codex","回复","a"*9999)
        state=buf.snapshot()
        self.assertNotIn("private",str(state))
        self.assertTrue(state["rows"][0]["truncated"])
        self.assertEqual(len(state["rows"][0]["text"]),6000)
        buf.finish("codex")
        self.assertEqual(buf.snapshot()["rows"][0]["status"],"正在执行命令")

    def test_parallel_bridge_no_preview_in_history(self):
        frames = []
        ready = {key: threading.Event() for key in agents.NAMES}
        release, done = threading.Event(), threading.Event()
        class Runner(room.Discussion):
            def run(self):
                try:
                    super().run()
                finally:
                    done.set()
        def reply(key, session, edit, prompt, folder, stop, progress, **options):
            self.assertNotIn("临时文字",prompt)
            progress("正在回复",key+"临时文字")
            ready[key].set()
            self.assertTrue(release.wait(5))
            return self.sid,"PASS"
        def requests():
            yield json.dumps(dict(op="start",body="测试",chair="codex",mode="discuss",live=True))
            task=frames[0]["task"]
            try:
                for event in ready.values():
                    self.assertTrue(event.wait(5))
                saved=room.load(task["id"])
                self.assertNotIn("临时文字",str(saved))
                yield json.dumps(dict(op="live",id=task["id"],version=saved["updated"],revision=-1))
                self.assertEqual(frames[-1]["type"],"live")
                self.assertEqual({r["text"] for r in frames[-1]["rows"]},{"agy临时文字","codex临时文字"})
            finally:
                release.set()
            self.assertTrue(done.wait(5))
            yield json.dumps(dict(op="get",id=task["id"]))
        with patch.multiple(room,HOME=self.folder,BASE=self.folder/"tasks",invoke=reply), \
             patch.object(duo,"Discussion",Runner), patch.object(duo,"emit",frames.append), \
             patch.object(sys,"stdin",requests()),patch("os.chdir"):
            duo.bridge()
            self.assertNotIn("临时文字",str(room.load(frames[-1]["task"]["id"])))
        self.assertEqual(frames[-1]["task"]["status"],"done")
        self.assertNotIn("live",frames[-1]["task"])
