"""Offline checks for model selection from the desktop bridge to each CLI."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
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


class ModelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        for mock in (patch.multiple(room, HOME=home, BASE=home / "tasks"),
                     patch.object(agents, "executable", side_effect=lambda key: key),
                     patch.object(room, "executable", side_effect=lambda key: key)):
            mock.start()
            self.addCleanup(mock.stop)

    def test_pinned_defaults_and_cli_flags(self):
        for participants in (["codex"], ["agy"], ["codex", "agy"]):
            job = room.make_job("新任务", participants=participants)
            self.assertEqual(job["models"], {"codex":"gpt-6.3-astra", "agy":"gemini-4-neon"})
            self.assertEqual(job["efforts"], {"codex":"xhigh", "agy":"high"})
            duo.check_efforts(job, {}, {})
        for key, flags in (("codex", ["--model", "gpt-6.3-astra", "-c", 'model_reasoning_effort="xhigh"']),
                           ("agy", ["--model", "gemini-4-neon-high"])):
            actual = agents.model_flags(key, job["models"][key], job["efforts"][key])
            self.assertEqual(actual, flags)
        with self.assertRaisesRegex(ValueError, "不匹配"):
            duo.check_efforts(job, {"codex":{"gpt-6.3-astra":{"efforts":["low"]}}}, {})

    def test_explicit_choices_and_old_tasks_do_not_get_repinned(self):
        old = room.make_job("旧任务", models={"codex":"custom","agy":""}, efforts={"codex":"low"})
        runner = room.Discussion(old)
        self.addCleanup(runner.lock.close)
        room.save(old, "done", "完成")
        follow = room.make_job("继续", uid=old["id"])
        self.assertEqual(follow["models"], old["models"])
        self.assertEqual(follow["efforts"], old["efforts"])
        del old["models"], old["efforts"]
        room.save(old, "done", "完成")
        legacy = room.make_job("继续", uid=old["id"])
        self.assertEqual(legacy["models"], {"codex":"", "agy":""})
        self.assertEqual(legacy["efforts"], {"codex":"", "agy":""})
        self.assertEqual(room.make_job("新任务")["efforts"]["codex"], "xhigh")

    @patch.object(subprocess, "run")
    def test_catalogs_keep_public_choices_only(self, run):
        run.return_value.stdout = json.dumps({"models": [
            {"slug": "a-1", "visibility": "list", "display_name": "First", "instructions": "omit",
             "supported_reasoning_levels": [{"effort": "low", "description": "omit"},
                                            {"effort": "persistent"}, {}, None, {"effort": "low"}]},
            {"slug": "hidden", "visibility": "hide"}, {"slug": "--bad"}, None, {"slug": "b-2"}
        ]}).encode()
        self.assertEqual(agents.model_options("codex"),
                         [{"id": "a-1", "name": "First", "efforts": ["low", "persistent"]},
                          {"id": "b-2", "name": "b-2"}])
        self.assertEqual(run.call_args.args[0], ["codex", "debug", "models"])
        run.return_value.stdout = b"Fetching...\nx-high\tX (High)\nx-high\tX (High)\n--bad\tBad\n"
        self.assertEqual(agents.model_options("agy"),
                         [{"id": "x", "name": "X", "efforts": ["high"], "requiresEffort": True}])
        self.assertEqual(run.call_args.args[0], ["agy", "models"])
        run.return_value.stdout = b"not json"
        self.assertEqual(agents.model_options("codex"), [])
        run.side_effect = subprocess.TimeoutExpired("agy", 20)
        self.assertEqual(agents.model_options("agy"), [])

    def test_agy_variants_group_only_matching_efforts(self):
        rows = agents.agy_options("neon-high\tNeon (High)\nneon-xhigh\tNeon (XHigh)\n"
                                  "carbon-medium\tCarbon (Medium)\ncarbon\tCarbon\n"
                                  "orchestrator-neon\tOrchestrator (Neon)\n"
                                  "unrelated-high\tUnrelated Model\n")
        self.assertEqual([r["id"] for r in rows], ["neon", "carbon", "orchestrator-neon", "unrelated-high"])
        self.assertEqual(rows[0]["efforts"], ["high", "xhigh"])
        self.assertTrue(rows[0]["requiresEffort"])
        self.assertEqual(rows[1], {"id": "carbon", "name": "Carbon", "efforts": ["medium"]})
        self.assertEqual(rows[2]["name"], "Orchestrator (Neon)")

    def test_validate_only_listed_levels_and_default_intersection(self):
        catalogs = {}
        rows = [{"id": "a", "efforts": ["low", "xhigh", "ultra"]},
                {"id": "b", "efforts": ["low", "xhigh"]}]
        with patch.object(duo, "model_options", return_value=rows), patch.object(duo, "emit") as emit:
            duo.send_models("codex", catalogs)
            self.assertEqual(emit.call_args.args[0]["defaultEfforts"], ["low", "xhigh"])
        catalogs["agy"] = {"c": {"requiresEffort": True, "efforts": ["high"]}}
        for key, model, level in (("codex", "b", "ultra"), ("codex", "", "ultra"),
                                  ("agy", "c", "low"), ("agy", "c", "")):
            job = room.make_job("task", models={key: model}, efforts={key: level})
            with self.assertRaisesRegex(ValueError, "不匹配"):
                duo.check_efforts(job, catalogs, {})
        duo.check_efforts(room.make_job("task", efforts={"codex": "xhigh"}), catalogs, {})

    def test_cli_efforts_on_start_and_resume(self):
        for session in (None, str(uuid4())):
            for edit in (False, True):
                for mid in ("", "test-model"):
                    default, body = agents.arguments("codex", session, edit, "test", mid)
                    self.assertNotIn("-c", default)
                    cmd, other = agents.arguments("codex", session, edit, "test", mid, "xhigh")
                    i = cmd.index("-c")
                    self.assertEqual(cmd[i+1], 'model_reasoning_effort="xhigh"')
                    self.assertEqual(cmd[:i] + cmd[i+2:], default)
                    self.assertEqual(other, body)
                self.assertEqual(agents.arguments("agy", session, edit, "x", "neon", "high"),
                                 agents.arguments("agy", session, edit, "x", "neon-high"))

    def test_default_and_explicit_cli_arguments(self):
        sid = str(uuid4())
        for key in agents.NAMES:
            for session in (None, sid):
                for edit in (True, False):
                    default, body = agents.arguments(key, session, edit, "test")
                    cmd, other = agents.arguments(key, session, edit, "test", "demo-1")
                    self.assertNotIn("--model", default)
                    self.assertEqual(body, other)
                    i = cmd.index("--model")
                    self.assertEqual(cmd[i+1], "demo-1")
                    self.assertEqual(cmd[:i] + cmd[i+2:], default)
                    if key == "codex" and session:
                        self.assertEqual(cmd[-5:], ["resume", "--model", "demo-1", sid, "-"])

    def test_invalid_choice_is_rejected_before_dispatch(self):
        for models in ("bad", {"foo": "x"}, {"agy": None}, {"codex": "--flag"},
                       {"codex": "x\n--flag"}, {"agy": ["a", "b"]}):
            with self.assertRaisesRegex(ValueError, "模型"):
                room.make_job("task", models=models)
        self.assertFalse(list(room.BASE.iterdir()))
        for efforts in ("bad", {"codex": "bogus"}, {"codex": []}, {"agy": "high"}, {"wrong": "low"}):
            with self.assertRaisesRegex(ValueError, "思考强度"):
                room.make_job("task", efforts=efforts)

    def test_bridge_request_and_followup(self):
        models = {"codex": "one", "agy": "two"}
        efforts = {"codex": "persistent", "agy": "high"}
        req = {"op": "start", "chair": "agy", "mode": "discuss", "body": "任务",
               "models": models, "efforts": efforts}
        sessions = {key: str(uuid4()) for key in agents.NAMES}
        calls = []
        finished = threading.Event()
        ready = {key: threading.Event() for key in agents.NAMES}
        def catalog(key):
            return [{"id": models[key], "efforts": [efforts[key]]}]

        def record(response):
            if response["type"] == "models":
                ready[response["key"]].set()
            else:
                print(json.dumps(response))

        class Runner(room.Discussion):
            def run(self):
                super().run()
                finished.set()

        def requests():
            for key in agents.NAMES:
                yield json.dumps({"op": "models", "key": key})
                self.assertTrue(ready[key].wait(5))
            yield json.dumps(req)
            self.assertTrue(finished.wait(5))

        def reply(key, session, edit, prompt, folder, stop, notice, model, effort):
            calls.append((key, session, model, effort))
            return sessions[key], "PASS"

        with patch.object(room, "invoke", reply):
            out = io.StringIO()
            with patch.object(sys, "stdin", requests()), patch.object(os, "chdir"), \
                    patch.object(duo, "model_options", catalog), patch.object(duo, "emit", record), \
                    patch.object(duo, "Discussion", Runner), contextlib.redirect_stdout(out):
                duo.bridge()
            state = json.loads(out.getvalue())
            self.assertTrue(state["started"])
            uid = state["task"]["id"]
            first = room.read(uid)
            self.assertEqual(first["models"], models)
            self.assertEqual(first["status"], "done", first["detail"])
            resumed = room.make_job("继续", chair="agy", uid=uid)
            self.assertEqual(resumed["models"], models)
            self.assertEqual(resumed["efforts"], efforts)
            self.assertEqual(len(calls), 8)
            for key, _, model, effort in calls:
                self.assertEqual((model, effort), (models[key], efforts[key]))
            self.assertIn("--model two-high", room.cli_resume(first))
            changed = {"codex": "three", "agy": ""}
            second = room.make_job("切换", chair="agy", uid=uid, models=changed, efforts={"codex": "low"})
            room.Discussion(second).run()
            self.assertEqual(second["status"], "done", second["detail"])
            self.assertEqual(len(calls), 16)
            self.assertNotIn("--model", room.cli_resume(second))
            for key, session, model, effort in calls[8:]:
                self.assertEqual((session, model, effort), (sessions[key], changed[key], second["efforts"][key]))
        saved = room.read(uid)
        self.assertEqual(saved["models"], changed)
        self.assertEqual(saved["efforts"], {"codex": "low", "agy": ""})
        for records in (saved["exchanges"], [m for m in saved["messages"] if m["who"] != "user"]):
            self.assertEqual(len(records), 16)
            for index, record in enumerate(records):
                task = first if index < 8 else second
                for field in ("model", "effort"):
                    self.assertEqual(record[field], task[field+"s"][record["who"]])
        self.assertIn("two · 思考强度 high", room.manuscript(saved))
        self.assertIn("思考强度 persistent", room.manuscript(saved))
        self.assertIn("three", room.manuscript(saved))


if __name__ == "__main__":
    unittest.main()
