"""Exercise the real HTTP and desktop task paths with local fixtures only."""
import http.client
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import duo
import remote
import room


class TailscaleCommands(unittest.TestCase):
    def test_status_forces_cli_without_shell_environment(self):
        me = dict(UserID=1, ID="mac", DNSName="desk.test.ts.net.", TailscaleIPs=["100.64.0.1"])
        response = json.dumps(dict(BackendState="Running", Self=me, CertDomains=["desk.test.ts.net"]))
        with patch.dict(os.environ, {"HOME": "/example"}, clear=True), \
                patch.object(remote, "tailscale", return_value="/example/Tailscale"), \
                patch.object(subprocess, "run") as run:
            run.return_value.stdout = response.encode()
            self.assertEqual(remote.network()[:2], ("100.64.0.1", "desk.test.ts.net"))
            self.assertEqual(run.call_args.args[0], ["/example/Tailscale", "status", "--json"])
            self.assertEqual(run.call_args.kwargs["env"], {"HOME": "/example", "TAILSCALE_BE_CLI": "1"})
            self.assertNotIn("TAILSCALE_BE_CLI", os.environ)

    def test_cert_also_uses_cli_without_changing_parent(self):
        with patch.dict(os.environ, {"TAILSCALE_BE_CLI": "0"}), \
                patch.object(remote, "tailscale", return_value="/example/Tailscale"), \
                patch.object(subprocess, "run") as run, patch.object(ssl, "SSLContext") as context:
            remote.certificate("desk.test.ts.net")
            self.assertEqual(run.call_args.args[0][:2], ["/example/Tailscale", "cert"])
            self.assertEqual(run.call_args.kwargs["env"]["TAILSCALE_BE_CLI"], "1")
            self.assertEqual(run.call_args.kwargs["stdout"], subprocess.DEVNULL)
            self.assertEqual(os.environ["TAILSCALE_BE_CLI"], "0")
            context.return_value.load_cert_chain.assert_called_once()

    def test_status_errors_distinguish_local_failures_without_leaking_output(self):
        with patch.object(remote, "tailscale", side_effect=ValueError("未找到 Tailscale")):
            with self.assertRaisesRegex(ValueError, "未找到 Tailscale"):
                remote.network()
        with patch.object(remote, "tailscale", return_value="/example/Tailscale"), \
                patch.object(subprocess, "run") as run:
            run.return_value.stdout = b"The Tailscale GUI failed to start: Another instance is already running."
            with self.assertRaisesRegex(ValueError, "JSON") as error:
                remote.network()
            self.assertNotIn("GUI", str(error.exception))
            for problem, message in [(PermissionError(), "执行权限"), (subprocess.TimeoutExpired("status", 6), "超时"),
                                     (subprocess.CalledProcessError(2, "status"), "退出码 2")]:
                with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                    run.side_effect = problem
                    remote.network()


class Phone(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        root = Path(temp.name)
        config, cert, key = root / "test.cnf", root / "test.crt", root / "test.key"
        config.write_text("[req]\ndistinguished_name=dn\nx509_extensions=ext\n[dn]\n"
                          "[ext]\nsubjectAltName=DNS:localhost\nbasicConstraints=CA:TRUE\n")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=localhost", "-config", str(config), "-out", str(cert), "-keyout", str(key)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        cls.server_context.load_cert_chain(cert, key)
        cls.client_context = ssl.create_default_context(cafile=str(cert))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.project = self.home / "example"
        self.project.mkdir()
        self.calls = []
        self.pending = threading.Event()
        self.peer = {"127.0.0.1": dict(id="test-device", name="Phone", ip="127.0.0.1", online=True)}
        for replacement in (patch.multiple(room, HOME=self.home, BASE=self.home / "tasks", invoke=self.invoke),
                            patch.multiple(remote, PORT=0, certificate=lambda domain: self.server_context,
                                           network=lambda: ("127.0.0.1", "localhost", "Mac", self.peer, []))):
            replacement.start()
            self.addCleanup(replacement.stop)
        self.ready = threading.Event()
        self.tasks = duo.TaskController()
        self.service = remote.MobileService(self.tasks, lambda msg: self.ready.set())
        self.assertFalse(self.service.configure({"action": "status"})["enabled"])
        self.service.configure({"action": "enable"})
        self.addCleanup(self.shutdown)
        self.assertTrue(self.ready.wait(3))
        self.host = self.service.server.host
        self.assertEqual(self.service.status()["url"], "https://" + self.host + "/")
        self.job = dict(body="test", chair="codex", mode="discuss", participants=["codex"])

    def shutdown(self):
        self.service.close()
        if self.tasks.running():
            self.tasks.active.stop.set()
            self.tasks.worker.join(3)

    def invoke(self, who, sid, edit, prompt, folder, stop, **opts):
        self.calls.append((who, edit, opts.get("full", False)))
        if edit and not opts.get("full"):
            opts["progress"]("正在验证", "preview")
            answer = opts["review"]("npm test", folder, "验证")
            self.pending.set()
            while not answer.done():
                if stop.wait(.01):
                    raise ValueError("stopped")
            return str(uuid4()), "accepted" if answer.result() else "declined"
        return str(uuid4()), "PASS"

    def post(self, route, data=None, status=200, **headers):
        conn = http.client.HTTPSConnection(self.host, timeout=5, context=self.client_context)
        try:
            defaults = {"Content-Type": "application/json", "Origin": "https://" + self.host}
            conn.request("POST", "/api/" + route, json.dumps(data or {}), {**defaults, **headers})
            response = conn.getresponse()
            result = json.loads(response.read())
            self.assertEqual(response.status, status, result.get("error"))
            return result
        finally:
            conn.close()

    def allow(self):
        info = self.service.configure({"action": "allow", "device": "test-device"})
        self.assertTrue(info["devices"][0]["allowed"])

    def finish(self, uid):
        self.tasks.worker.join(4)
        self.assertFalse(self.tasks.running())
        return self.post("state", {"id": uid})["task"]

    def test_topology_is_same_owner_and_never_uses_lan(self):
        def device(ip, ident, system, owner=1):
            return dict(TailscaleIPs=[ip], UserID=owner, ID=ident, OS=system, HostName=ident,
                        DNSName=ident + ".test.ts.net.")
        info = dict(BackendState="Running", CertDomains=["here.test.ts.net"],
                    Self=device("100.64.0.1", "here", "macOS"),
                    Peer={"a": device("100.64.0.2", "other", "iOS", 2),
                          "b": device("100.64.0.3", "mine", "iOS"),
                          "c": device("100.64.0.4", "work", "macOS")})
        host, domain, _, peers, macs = remote.topology(info)
        self.assertEqual(domain, "here.test.ts.net")
        self.assertEqual(host, "100.64.0.1")
        self.assertEqual(set(peers), {"100.64.0.3"})
        self.assertEqual(macs[0]["url"], "https://work.test.ts.net:0/")
        with self.assertRaises(ValueError):
            remote.topology(dict(info, CertDomains=[]))
        info["Self"]["TailscaleIPs"] = ["192.168.1.2"]
        with self.assertRaises(ValueError):
            remote.topology(info)
        info["BackendState"] = "Stopped"
        with self.assertRaises(ValueError):
            remote.topology(info)

    def test_static_allowlist_and_origin(self):
        for path in [*remote.ASSETS, "/../src/duo.py", "/api/state", "/app.js"]:
            conn = http.client.HTTPSConnection(self.host, timeout=5, context=self.client_context)
            try:
                conn.request("GET", path)
                response = conn.getresponse()
                self.assertEqual(response.status, 200 if path in remote.ASSETS else 404)
                self.assertIn("frame-ancestors 'none'", response.getheader("Content-Security-Policy"))
                self.assertTrue(response.read())
            finally:
                conn.close()
        self.post("state", status=401)
        self.allow()
        self.post("state", status=403, Origin="https://example.org")
        self.post("state", status=403, Host="example.org")
        self.post("state", status=403, **{"Content-Type": "text/plain"})
        self.post("previewFile", status=404)
        self.post("mobile", {"action": "enable"}, 404)

    def test_nullable_tailscale_fields_do_not_hide_healthy_devices(self):
        me = dict(UserID=1, ID="self", DNSName="Desk.Test.Ts.Net.", TailscaleIPs=["100.64.0.1"])
        phone = dict(UserID=1, ID="phone", TailscaleIPs=[None, "invalid", "100.64.0.2"], OS="iOS")
        status = dict(BackendState="Running", Self=me, CertDomains=[None, "DESK.TEST.TS.NET."],
                      Peer={"ok": phone, "empty": None, "noip": dict(phone, TailscaleIPs=None),
                            "noos": dict(phone, OS=None), "nodns": dict(phone, OS="macOS", DNSName=None)})
        _, domain, _, peers, macs = remote.topology(status)
        self.assertEqual(domain, "desk.test.ts.net")
        self.assertEqual(list(peers), ["100.64.0.2"])
        self.assertEqual(macs, [])
        for field in ("DNSName", "TailscaleIPs"):
            with self.assertRaises(ValueError):
                remote.topology(dict(status, Self=dict(me, **{field: None})))

    def test_startup_failure_resets_and_can_retry(self):
        self.service.close()
        updates = []
        def receive(msg):
            updates.append(msg)
            self.ready.set()
        self.service.emit = receive
        self.ready.clear()
        with patch.object(remote, "network", side_effect=TypeError("bad device data")):
            self.service.configure({"action": "enable"})
            self.assertTrue(self.ready.wait(2))
        self.assertFalse(updates[-1]["starting"])
        self.assertIn("error", updates[-1])
        self.ready.clear()
        self.service.configure({"action": "enable"})
        self.assertTrue(self.ready.wait(2))
        self.assertTrue(updates[-1]["enabled"])

    def test_failed_peer_refresh_is_shared_and_does_not_block_desktop(self):
        self.allow()
        self.service.checked = -100
        entered, resume = threading.Event(), threading.Event()
        def offline():
            entered.set()
            resume.wait(3)
            raise ValueError("offline")
        with patch.object(remote, "network", side_effect=offline) as fetch, ThreadPoolExecutor(5) as pool:
            requests = [pool.submit(self.post, "state", status=503) for _ in range(4)]
            try:
                self.assertTrue(entered.wait(2))
                status = pool.submit(self.service.configure, {"action": "status"}).result(timeout=1)
                self.assertTrue(status["enabled"])
            finally:
                resume.set()
            for response in requests:
                response.result(timeout=3)
            self.post("state", status=503)
            self.assertEqual(fetch.call_count, 1)
        self.service.retry_after = 0
        self.post("state")

    def test_revoke_cancels_slow_grant_without_blocking_bridge(self):
        entered, resume = threading.Event(), threading.Event()
        def delayed():
            entered.set()
            resume.wait(3)
            return ("127.0.0.1", "localhost", "Mac", self.peer, [])
        with patch.object(remote, "network", side_effect=delayed):
            try:
                self.service.dispatch({"action": "allow", "device": "test-device"})
                self.assertTrue(entered.wait(1))
                worker = self.service.updating
                self.assertTrue(self.service.status()["checking"])
                self.service.dispatch({"action": "revoke", "device": "test-device"})
            finally:
                resume.set()
            worker.join(2)
            self.assertFalse(worker.is_alive())
        self.assertFalse(self.service.status()["checking"])
        self.post("state", status=401)

    def test_only_mac_can_grant_and_revoke_device_with_no_bearer_or_pin(self):
        self.post("mobile", {"action": "allow", "device": "test-device"}, 401)
        self.assertIn("error", self.service.configure({"action": "allow", "device": "unknown"}))
        self.allow()
        self.post("state")
        self.peer["127.0.0.1"]["id"] = "replacement"
        self.post("state", status=401)
        self.peer["127.0.0.1"]["id"] = "test-device"
        self.post("state")
        self.service.configure({"action": "revoke", "device": "test-device"})
        self.post("state", status=401)
        self.allow()
        self.service.configure({"action": "disable"})
        self.assertFalse(self.service.allowed)
        self.assertFalse(self.service.status()["enabled"])

    def test_rejects_unknown_peers_and_changed_network(self):
        self.allow()
        self.peer.clear()
        self.post("state", status=403)
        self.service.checked = -100
        with patch.object(remote, "network", side_effect=ValueError):
            self.post("state", status=503)

    def test_full_access_consent_follows_desktop_rules(self):
        self.allow()
        full = dict(self.job, mode="full", schedule="serial")
        self.post("start", full, 409)
        self.assertEqual(self.calls, [])
        uid = self.post("start", dict(full, confirmFull=True))["id"]
        task = self.finish(uid)
        self.assertEqual(self.calls, [("codex", True, True)])
        self.assertEqual(task["fullAccessAgents"], ["codex"])
        self.assertNotIn("sessions", task)
        self.assertNotIn("exchanges", task)
        follow = dict(full, id=uid, version=task["updated"])
        self.assertNotIn("task", self.post("state", follow))
        self.post("start", dict(follow, participants=["codex", "agy"]), 409)
        self.post("start", follow)
        self.assertEqual(self.finish(uid)["status"], "done")
        self.post("start", follow, 409)
        follow.update(version=room.read(uid)["updated"])
        self.post("start", dict(follow, mode="discuss"))
        task = self.finish(uid)
        self.assertNotIn("fullAccessAgents", task)
        self.post("start", dict(follow, version=task["updated"]), 409)
        self.assertEqual(self.calls[-1], ("codex", False, False))

    def test_only_codex_gets_full_access_in_review(self):
        self.allow()
        full = dict(self.job, mode="full", participants=["codex", "agy"], schedule="review")
        self.post("start", full, 409)
        uid = self.post("start", dict(full, confirmFull=True))["id"]
        task = self.finish(uid)
        self.assertEqual(task["fullAccessAgents"], ["codex"])
        self.assertEqual(task["schedule"], "review")
        self.assertEqual(self.calls, [("codex", True, True), ("agy", False, False)] * 2)
        for schedule in ("serial", "parallel"):
            self.post("start", dict(full, schedule=schedule, id=uid, version=task["updated"]), 409)
        self.post("start", dict(full, id=uid, version=task["updated"]))
        task = self.finish(uid)
        self.assertEqual(self.calls, [("codex", True, True), ("agy", False, False)] * 4)
        self.post("start", dict(full, schedule="serial", id=uid, version=task["updated"], confirmFull=True))
        task = self.finish(uid)
        self.assertEqual(task["fullAccessAgents"], ["codex", "agy"])
        self.post("start", dict(full, id=uid, version=task["updated"]))
        task = self.finish(uid)
        self.assertEqual(task["fullAccessAgents"], ["codex"])
        self.post("start", dict(full, schedule="serial", id=uid, version=task["updated"]), 409)
        switch = dict(full, id=uid, version=task["updated"], executor="agy")
        self.post("start", switch, 409)
        self.post("start", dict(switch, confirmFull=True))
        task = self.finish(uid)
        self.assertEqual(task["executor"], "agy")
        self.assertEqual(task["fullAccessAgents"], ["agy"])
        self.assertEqual(self.calls[-4:], [("agy", True, True), ("codex", False, False)] * 2)
        self.assertEqual(task["messages"][-5]["executor"], "agy")
        self.post("start", dict(switch, version=task["updated"], executor="codex"), 409)
        self.post("start", dict(full, id=uid, version=task["updated"]))
        self.assertEqual(self.finish(uid)["executor"], "agy")

    def test_phone_cannot_inject_desktop_operations_or_files(self):
        self.allow()
        for changes in ({"op": "reveal"}, {"files": [str(self.home)]}, {"folders": [str(self.home)]},
                        {"mode": "edit"}, {"body": " "}, {"mode": "other"}, {"body": "x" * 16001},
                        {"models": {"codex": "unlisted-model"}}):
            self.post("start", dict(self.job, **changes), 409)
        self.assertEqual(self.calls, [])
        self.post("logout")
        self.post("state", status=401)

    def test_desktop_edit_phone_approval_and_stale_run(self):
        self.allow()
        with self.tasks.lock:
            uid = self.tasks.execute(dict(self.job, op="start", mode="edit", live=True,
                                          folders=[str(self.project)]))
        self.assertTrue(self.pending.wait(3))
        state = self.post("state", {"id": uid})
        self.assertEqual(state["live"]["rows"][0]["text"], "preview")
        self.assertTrue(state["awaiting"])
        approval = state["live"]["approvals"][0]
        self.assertEqual(approval["command"], "npm test")
        req = dict(id=uid, run=state["run"], token=approval["token"], allow=True)
        self.post("start", self.job, 409)
        self.post("approve", dict(req, run="stale"), 409)
        self.post("approve", dict(req, allow="yes"), 409)
        self.post("approve", req)
        self.post("approve", req, 409)
        self.assertEqual(self.finish(uid)["messages"][-1]["text"], "accepted")

    def test_phone_edit_desktop_denial_then_phone_stop(self):
        self.allow()
        self.service.configure({"action": "add", "paths": [str(self.project)]})
        job = dict(self.job, mode="edit", folders=[str(self.project)])
        uid = self.post("start", job)["id"]
        self.assertTrue(self.pending.wait(3))
        state = self.post("state", {"id": uid})
        token = state["live"]["approvals"][0]["token"]
        with self.tasks.lock:
            self.tasks.execute(dict(op="approve", id=uid, token=token, allow=False))
        task = self.finish(uid)
        self.assertEqual(task["messages"][-1]["text"], "declined")
        self.pending.clear()
        self.post("start", dict(job, id=uid, version=task["updated"]))
        self.assertTrue(self.pending.wait(3))
        self.post("stop", {"id": uid, "run": state["run"]}, 409)
        self.post("stop", {"id": uid, "run": self.post("state")["run"]})
        self.assertEqual(self.finish(uid)["status"], "stopped")
