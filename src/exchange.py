"""Task-scoped A2A 1.0 HTTP+JSON subset: agent discovery and synchronous SendMessage."""
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import secrets
import threading
from uuid import uuid4


def message(text, context, role):
    return {"messageId": str(uuid4()), "role": role, "contextId": context,
            "parts": [{"text": text}]}


class Endpoint:
    """One loopback endpoint per participant. Only the local coordinator has the bearer."""
    def __init__(self, name, context, respond):
        self.context = context
        self.token = secrets.token_urlsafe(32)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def send_obj(self, status, doc):
                body = json.dumps(doc, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def allowed(self):
                return (not self.headers.get("Origin") and
                        secrets.compare_digest(self.headers.get("Authorization", "").encode(),
                                               ("Bearer " + outer.token).encode()))

            def do_GET(self):
                if self.path != "/.well-known/agent-card.json":
                    return self.send_obj(404, {})
                if not self.allowed():
                    return self.send_obj(401, {})
                self.send_obj(200, outer.card)

            def do_POST(self):
                if self.path != "/message:send":
                    return self.send_obj(404, {})
                if not self.allowed():
                    return self.send_obj(401, {})
                try:
                    size = int(self.headers["Content-Length"])
                    if size <= 0:
                        raise ValueError()
                    request = json.loads(self.rfile.read(size))
                    m = request["message"]
                    if (m["role"] != "ROLE_USER" or m["contextId"] != context or
                            not m["messageId"] or not m["parts"]):
                        raise ValueError()
                    prompt = "".join(p["text"] for p in m["parts"])
                except (KeyError, ValueError, TypeError):
                    return self.send_obj(400, {"detail": "消息或任务编号无效"})
                try:
                    sid, reply = respond(prompt)
                    doc = message(reply, context, "ROLE_AGENT")
                    doc["metadata"] = {"session": sid}
                    self.send_obj(200, {"message": doc})
                except Exception as exc:
                    self.send_obj(500, {"detail": str(exc) or "操作已取消"})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = self.server.server_address
        url = "http://%s:%s" % self.address
        self.card = {
            "name": name, "description": "AgentDuo 本地协作成员", "version": "1.0.0",
            "supportedInterfaces": [{"url": url, "protocolBinding": "HTTP+JSON",
                                     "protocolVersion": "1.0"}],
            "capabilities": {}, "defaultInputModes": ["text/plain"],
            "defaultOutputModes": ["text/plain"],
            "securitySchemes": {"local": {"httpAuthSecurityScheme": {"scheme": "Bearer"}}},
            "securityRequirements": [{"schemes": {"local": {"list": []}}}],
            "skills": [{"id": "pair", "name": "协作", "description": "独立提案、回应与评审",
                        "tags": ["coding", "review"]}]
        }
        self.worker = threading.Thread(target=self.server.serve_forever, args=(.05,), daemon=True)

    def request(self, path, body=None):
        # A direct loopback connection never uses a machine-wide HTTP proxy.
        conn = http.client.HTTPConnection(*self.address, timeout=1850)
        try:
            headers = {"Authorization": "Bearer " + self.token, "A2A-Version": "1.0",
                       "Content-Type": "application/json"}
            conn.request("POST" if body else "GET", path, body, headers)
            res = conn.getresponse()
            doc = json.loads(res.read())
            if res.status != 200:
                raise ValueError(doc.get("detail", "本机 A2A 通信异常"))
            return doc
        finally:
            conn.close()

    def send(self, prompt):
        payload = {"message": message(prompt, self.context, "ROLE_USER")}
        reply = self.request("/message:send", json.dumps(payload, ensure_ascii=False).encode())["message"]
        if reply["contextId"] != self.context or reply["role"] != "ROLE_AGENT":
            raise ValueError("收到其他任务的回应。")
        return reply["metadata"]["session"], reply["parts"][0]["text"]

    def __enter__(self):
        self.worker.start()
        try:
            self.request("/.well-known/agent-card.json")
        except Exception:
            self.close()
            raise
        return self

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join()

    def __exit__(self, *args):
        self.close()
