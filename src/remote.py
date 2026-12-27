"""Phone companion. The desktop owns the listener, device grants and shared runner."""
import ipaddress
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import ssl
import tempfile
import shutil
import subprocess
import threading
import time

from agents import DEFAULT_SETTINGS, NAMES
from room import listing, read, workspace_paths, MODES

PORT = 47631
UI = Path(__file__).resolve().parents[1] / "ui"
ASSETS = {
    "/": ("mobile/index.html", "text/html; charset=utf-8"),
    "/mobile.css": ("mobile/mobile.css", "text/css"),
    "/mobile.js": ("mobile/mobile.js", "text/javascript"),
    "/icon.png": ("mobile/icon.png", "image/png"),
    "/manifest.webmanifest": ("mobile/manifest.webmanifest", "application/manifest+json"),
    "/markdown.js": ("markdown.js", "text/javascript"),
    "/markdown.css": ("markdown.css", "text/css"),
    "/vendor/markdown-it.min.js": ("vendor/markdown-it.min.js", "text/javascript"),
}


def dns_name(device):
    domain = device.get("DNSName", "").rstrip(".").lower()
    if re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+ts\.net", domain):
        return domain


def topology(status):
    me = status.get("Self") or {}
    if status.get("BackendState") != "Running" or not me.get("UserID") or not me.get("ID"):
        raise ValueError("请先在 Mac 上登录并连接 Tailscale。")
    domain = dns_name(me)
    if not domain or domain not in (status.get("CertDomains") or []):
        raise ValueError("请在 Tailscale 中启用 MagicDNS 和 HTTPS 证书。")

    def address(device):
        return next((ip for ip in device.get("TailscaleIPs", [])
                     if ipaddress.ip_address(ip) in ipaddress.ip_network("100.64.0.0/10")), None)

    host = address(me)
    if not host:
        raise ValueError("未检测到 Tailscale IPv4 地址。")
    peers, macs = {}, []
    for device in (status.get("Peer") or {}).values():
        if device.get("UserID") != me["UserID"] or not device.get("ID"):
            continue
        ip, name = address(device), device.get("HostName") or device.get("OS", "")
        if not ip:
            continue
        system = device.get("OS", "").lower()
        if system in ("ios", "android"):
            peers[ip] = dict(id=device["ID"], name=name, ip=ip, online=bool(device.get("Online")))
        elif system == "macos" and dns_name(device):
            macs.append(dict(name=name, url=f"https://{dns_name(device)}:{PORT}/", online=bool(device.get("Online"))))
    return host, domain, me.get("HostName") or "Mac", peers, macs


def tailscale():
    cli = next((p for p in ("/Applications/Tailscale.app/Contents/MacOS/Tailscale",
                            "/usr/local/bin/tailscale", "/opt/homebrew/bin/tailscale")
                if Path(p).is_file()), None) or shutil.which("tailscale")
    if not cli:
        raise ValueError("未找到 Tailscale，请先安装并登录。")
    return cli


def network():
    try:
        result = subprocess.run([tailscale(), "status", "--json"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, check=True, timeout=6)
        status = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError("读取 Tailscale 失败，请检查连接后重试。") from None
    return topology(status)


def certificate(domain):
    """Keep exported key material only while importing it into the TLS context."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        with tempfile.TemporaryDirectory(prefix="agentduo-tls-") as folder:
            cert, key = Path(folder) / "cert.pem", Path(folder) / "key.pem"
            subprocess.run([tailscale(), "cert", "--min-validity=336h", "--cert-file", str(cert),
                            "--key-file", str(key), domain], check=True, timeout=110,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            context.load_cert_chain(cert, key)
    except (OSError, subprocess.SubprocessError):
        raise ValueError("无法取得 HTTPS 证书，请检查 Tailscale 的证书设置和网络后重试。") from None
    return context


class Rejected(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


def fields(record, keys):
    return {k: record[k] for k in keys.split() if k in record}


def projects(rows, extra):
    # Only offer desktop-known roots. A project choice sets cwd, never a
    # security boundary for a full-access turn.
    values = [*extra, *(path for row in rows for path in row.get("folders", []))]
    return list(dict.fromkeys(values))


class MobileService:
    def __init__(self, tasks, emit):
        self.tasks, self.emit = tasks, emit
        self.lock = threading.RLock()
        self.server = self.starting = None
        self.allowed = set()
        self.extra = []
        self.peers = {}
        self.macs = []

    def status(self):
        if not self.server:
            return dict(type="mobile", enabled=False, starting=self.starting is not None)
        devices = [dict(peer, allowed=peer["id"] in self.allowed) for peer in self.peers.values()]
        return dict(type="mobile", enabled=True, url=self.server.origin + "/",
                    extra=self.extra.copy(), devices=devices)

    def enable(self):
        # Issuance can take a minute. Keep desktop tasks and cancellation responsive.
        try:
            host, domain, name, peers, macs = network()
            context = certificate(domain)
            with self.lock:
                if self.starting is not threading.current_thread():
                    return
                self.server = Server((host, PORT), domain, context, self)
                self.name, self.peers, self.macs = name, peers, macs
                self.checked = time.monotonic()
                self.starting = None
                threading.Thread(target=self.server.serve_forever, args=(0.15,), daemon=True).start()
                threading.Thread(target=self.server.renew, daemon=True).start()
                self.emit(self.status())
        except (ValueError, OSError) as exc:
            with self.lock:
                if self.starting is threading.current_thread():
                    self.starting = None
                    message = str(exc) if isinstance(exc, ValueError) else "无法监听 Tailscale 地址，请检查连接和端口占用。"
                    self.emit(dict(self.status(), error=message))

    def refresh(self):
        host, domain, name, peers, macs = network()
        if host != self.server.server_address[0] or domain != self.server.domain:
            raise ValueError("地址已变更，请在 Mac 上重新开启手机连接。")
        self.allowed.intersection_update(p["id"] for p in peers.values())
        self.name, self.peers, self.macs = name, peers, macs
        self.checked = time.monotonic()

    def configure(self, req):
        """Only desktop stdin can start the listener or authorize a device."""
        action = req.get("action")
        if action == "disable":
            self.close()
        with self.lock:
            try:
                if action == "enable" and not self.server and not self.starting:
                    self.starting = threading.Thread(target=self.enable, daemon=True)
                    self.starting.start()
                elif self.server:
                    if action in ("refresh", "allow"):
                        self.refresh()
                    if action == "allow":
                        if req.get("device") not in [p["id"] for p in self.peers.values()]:
                            raise ValueError("设备已变化，请刷新后重新选择。")
                        self.allowed.add(req["device"])
                    elif action == "revoke":
                        self.allowed.discard(req.get("device"))
                    elif action == "add":
                        self.extra = workspace_paths([*self.extra, *req["paths"]])
                return self.status()
            except (ValueError, OSError) as exc:
                return dict(self.status(), error=str(exc))

    def close(self):
        with self.lock:
            server, self.server = self.server, None
            self.starting = None
            self.allowed.clear()
            self.extra = []
        if server:
            server.closed.set()
            server.shutdown()
            server.server_close()

    def identify(self, server, address):
        if server is not self.server:
            raise Rejected(403, "远程访问已关闭。")
        if time.monotonic() - self.checked > 30:
            try:
                self.refresh()
            except (OSError, ValueError):
                raise Rejected(503, "请检查 Mac 的 Tailscale 连接。") from None
        if address not in self.peers:
            raise Rejected(403, "请使用同一 Tailscale 账号的手机访问。")
        return self.peers[address]["id"]

    def request(self, server, address, route, data):
        with self.lock:
            peer = self.identify(server, address)
            if peer not in self.allowed:
                raise Rejected(401, "请在 Mac 的「连接手机」中允许这台设备。")
            if route == "/api/logout":
                self.allowed.discard(peer)
                self.emit(self.status())
                return {}
            with self.tasks.lock:
                if route == "/api/state":
                    return self.state(data)
                if route == "/api/start":
                    uid = self.start(data)
                elif route in ("/api/stop", "/api/approve"):
                    if not self.tasks.running() or self.tasks.run_id != data.get("run"):
                        raise ValueError("任务已变更，请刷新后再操作。")
                    uid = self.tasks.execute(dict(op=route.split("/")[-1], **fields(data, "id token allow")))
                else:
                    raise Rejected(404, "操作不可用。")
                self.emit({"type": "mobileActivity", "active": uid})
                return {"id": uid}

    def start(self, data):
        keys = "id version chair mode participants schedule folders models efforts body confirmFull"
        if set(data).difference(keys.split()) or data.get("mode") not in MODES:
            raise ValueError("请检查任务设置。")
        if not isinstance(data.get("body"), str) or len(data["body"]) > 16000:
            raise ValueError("任务内容最长 16000 字。")
        data["body"].encode("utf-8")
        uid = data.get("id")
        rows = listing()
        old = {}
        if uid is not None:
            if not any(row["id"] == uid for row in rows):
                raise ValueError("会话不存在。")
            old = read(uid)
        paths = data.get("folders", old.get("folders", []))
        allowed = projects(rows, self.extra)
        if (not isinstance(paths, list) or any(path not in allowed for path in paths)
                or workspace_paths(paths) != paths):
            raise ValueError("请选择 Mac 上已有的项目。")
        participants = data.get("participants", old.get("participants", NAMES))
        if data["mode"] == "edit" and old and old["chair"] not in participants:
            raise ValueError("项目内编辑需要主持人参与。")
        for key, model in data.get("models", {}).items():
            if (model and model not in self.tasks.catalogs.get(key, {}) and
                    model != old.get("models", {}).get(key) and model != DEFAULT_SETTINGS[key]["model"]):
                raise ValueError("请从 Mac 的模型列表中选择。")
        return self.tasks.execute(dict(op="start", live=True, **data))

    def state(self, data):
        rows, running = listing(), self.tasks.running()
        active = running.d["id"] if running else None
        uid = data.get("id")
        result = dict(name=self.name, macs=self.macs,
                      rows=[fields(r, "id title status updated folders mode chair") for r in rows],
                      projects=projects(rows, self.extra), active=active, run=self.tasks.run_id if active else None,
                      awaiting=bool(running and running.live and running.live.awaiting()),
                      health=self.tasks.health.copy(), catalogs=self.tasks.catalogs.copy(), defaults=DEFAULT_SETTINGS)
        if uid:
            row = next((r for r in rows if r["id"] == uid), None)
            if not row:
                result["removed"] = True
            elif row["updated"] != data.get("version"):
                task = read(uid)
                public = fields(task, "id title status detail chair mode participants schedule models efforts "
                                      "folders updated fullAccessAgents")
                public["messages"] = [fields(m, "time who stage text model effort notice mode participants")
                                      for m in task["messages"]]
                result["task"] = public
            if uid == active and running.live:
                preview = running.live.snapshot()
                result["live"] = dict(revision=preview["revision"], approvals=preview["approvals"],
                                      rows=[fields(r, "who stage time status text truncated") for r in preview["rows"]])
        return result


class Server(ThreadingHTTPServer):
    def __init__(self, address, domain, context, service):
        self.service, self.domain, self.context = service, domain, context
        self.closed = threading.Event()
        super().__init__(address, Handler)
        self.host = f"{domain}:{self.server_port}"
        self.origin = "https://" + self.host

    def renew(self):
        while not self.closed.wait(86400):
            try:
                self.context = certificate(self.domain)
            except ValueError as exc:
                with self.service.lock:
                    if self.service.server is self:
                        self.service.emit(dict(self.service.status(), error=str(exc)))

    def finish_request(self, request, client_address):
        # A stalled handshake must not block accept() or shutdown().
        try:
            with self.context.wrap_socket(request, server_side=True) as tls:
                super().finish_request(tls, client_address)
        except (ssl.SSLError, ConnectionError, TimeoutError):
            pass

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(10)
        return sock, addr


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def reply(self, status, body, mime="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def handle_request(self):
        # Consume the bounded body even on rejected POSTs. Closing a socket
        # with unread TLS records can reset the connection before the error arrives.
        lengths = self.headers.get_all("Content-Length", [])
        if ("Transfer-Encoding" in self.headers or len(lengths) > 1
                or (lengths and not re.fullmatch(r"[0-9]{1,6}", lengths[0]))):
            self.close_connection = True
            raise Rejected(400, "请求格式无效。")
        length = int(lengths[0]) if lengths else 0
        if length > 131072 or (self.command == "GET" and length):
            self.close_connection = True
            raise Rejected(413, "请求长度无效。")
        body = self.rfile.read(length)
        if len(body) != length:
            self.close_connection = True
            raise Rejected(400, "请求内容不完整。")
        if self.headers.get_all("Host") != [self.server.host]:
            raise Rejected(403, "请使用 Mac 上显示的连接地址。")
        service, address = self.server.service, self.client_address[0]
        if self.command == "GET":
            with service.lock:
                service.identify(self.server, address)
            if self.path not in ASSETS:
                raise Rejected(404, "未找到页面。")
            filename, mime = ASSETS[self.path]
            return self.reply(200, (UI / filename).read_bytes(), mime)
        if (self.headers.get_all("Origin") != [self.server.origin] or
                self.headers.get_content_type() != "application/json"):
            raise Rejected(403, "请求来源无效。")
        data = json.loads(body.decode())
        if not isinstance(data, dict):
            raise Rejected(400, "请求格式无效。")
        response = service.request(self.server, address, self.path, data)
        self.reply(200, response)

    def do_GET(self):
        try:
            self.handle_request()
        except Rejected as exc:
            self.reply(exc.status, {"error": exc.message})
        except (ConnectionError, TimeoutError):
            pass
        except (KeyError, AttributeError, TypeError, RecursionError, UnicodeError, json.JSONDecodeError):
            self.reply(400, {"error": "请检查请求内容。"})
        except ValueError as exc:
            self.reply(409, {"error": str(exc)})
        except Exception:
            self.reply(500, {"error": "Mac 无法完成请求，请检查 AgentDuo。"})

    do_POST = do_GET
