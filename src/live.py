"""Desktop previews and separate local activity. Keep partial output out of transcripts."""
import json
import os
import selectors
import shlex
import subprocess
import threading
from concurrent.futures import Future
from uuid import UUID, uuid4

from activity import Activity


class Preview:
    def __init__(self):
        self.lock = threading.Lock()
        self.rows = {}
        self.pending = {}
        self.revision = 0
        self.steps = {}
        self.steps_revision = 0

    def begin(self, records):
        with self.lock:
            self.rows = {who: dict(who=who, stage=r["stage"], time=r["time"],
                                   status="正在连接", text="") for who, r in records.items()}
            self.steps = {}
            if "agy" in self.rows:
                self.rows["agy"]["activityId"] = uuid4().hex
            self.revision += 1
            self.steps_revision = self.revision

    def step(self, key, item):
        with self.lock:
            if "agy" in self.rows:
                # Replacement keeps already published snapshots immutable.
                self.steps[key] = item
                self.revision += 1
                self.steps_revision = self.revision

    def update(self, who, status, text=None):
        with self.lock:
            row = self.rows.get(who)
            if row is not None:
                row["status"] = status
                if text is not None:
                    row["text"] = text[-6000:]
                    row["truncated"] = len(text) > 6000
                self.revision += 1

    def finish(self, who):
        with self.lock:
            pending = [result for details, result in self.pending.values() if details["who"] == who]
            row = self.rows.pop(who, None)
            activity = None
            if who == "agy" and row and self.steps:
                steps = [dict(item, state="unfinished") if item["state"] in ("running", "pending")
                         else item for item in self.steps.values()]
                activity = (row["activityId"], steps)
                self.steps = {}
            self.revision += 1
        for result in pending:
            result.cancel()
        return activity

    def withdrawn(self, token, result):
        if result.cancelled():
            with self.lock:
                details, _ = self.pending.pop(token)
                row = self.rows.get(details["who"])
                if row is not None:
                    row["status"] = "审批已撤回"
                self.revision += 1

    def request(self, who, command, cwd, reason):
        with self.lock:
            token, result = uuid4().hex, Future()
            row = self.rows[who]
            self.pending[token] = (dict(token=token, who=who, command=command, cwd=cwd,
                                        stage=row["stage"], reason=reason), result)
            result.add_done_callback(lambda future: self.withdrawn(token, future))
            row["status"] = "等待你审批命令"
            self.revision += 1
            return result

    def answer(self, token, allow):
        with self.lock:
            if (not isinstance(token, str) or token not in self.pending or type(allow) is not bool
                    or self.pending[token][0]["who"] not in self.rows):
                raise ValueError("审批已失效或已处理，请查看当前请求。")
            details, result = self.pending[token]
            if not result.set_running_or_notify_cancel():
                raise ValueError("该审批已撤回。")
            del self.pending[token]
            self.rows[details["who"]]["status"] = "已允许本次命令" if allow else "已拒绝本次命令"
            self.revision += 1
            result.set_result(allow)

    def awaiting(self):
        with self.lock:
            return bool(self.pending)

    def snapshot(self, since=None):
        with self.lock:
            rows = [row.copy() for row in self.rows.values()]
            for row in rows:
                if row["who"] == "agy" and (type(since) is not int or since < self.steps_revision):
                    row["steps"] = list(self.steps.values())
            return {"revision": self.revision, "rows": rows,
                    "approvals": [details.copy() for details, _ in self.pending.values()]}


TOOLS = {
    "commandExecution": "正在执行命令", "command_execution": "正在执行命令", "run_command": "正在执行命令",
    "fileChange": "正在修改文件", "file_change": "正在修改文件", "edit_file": "正在修改文件",
    "write_file": "正在写入文件", "view_file": "正在读取文件", "read_file": "正在读取文件",
    "list_dir": "正在查看目录", "grep_search": "正在搜索文件", "search": "正在搜索",
    "webSearch": "正在搜索", "web_search": "正在搜索", "mcpToolCall": "正在使用工具",
}


class NativeEvents:
    """Keep public text separate from the local activity display."""
    def __init__(self, key, update, activity=None):
        self.key, self.update = key, update
        self.activity = Activity(activity) if activity and key == "agy" else None
        self.part, self.text = None, ""

    def delta(self, part, text):
        if not isinstance(text, str) or not text:
            return
        if part != self.part:
            self.part, self.text = part, ""
        self.text = (self.text + text)[-6001:]
        self.update("正在回复", self.text)

    def feed(self, event):
        if self.key == "agy":
            kind = event.get("event")
            step = event.get("step_update")
            if kind == "init":
                self.update("已连接，等待回复")
            elif kind == "step_update" and isinstance(step, dict):
                if self.activity:
                    self.activity.native(step)
                if step.get("step_type") == "agent_response":
                    self.delta(step.get("step_index"), step.get("text_delta"))
                elif step.get("step_type") == "thinking" and step.get("state") == "ACTIVE":
                    self.update("正在分析")
                elif step.get("step_type") == "tool":
                    info = step.get("tool_info")
                    failed = step.get("error") or (isinstance(info, dict) and info.get("error"))
                    self.update("工具调用失败" if failed or step.get("state") in ("FAILED", "ERROR") else
                                "已取消" if step.get("state") in ("CANCELLED", "CANCELED") else
                                "工具调用完成" if step.get("state") == "DONE" else
                                TOOLS.get(str(step.get("tool_name")), "正在使用工具"))
            return
        kind, item = event.get("type"), event.get("item")
        if kind in ("thread.started", "turn.started"):
            self.update("已连接，等待回复")
        elif isinstance(item, dict) and kind in ("item.started", "item.updated", "item.completed"):
            typ = str(item.get("type"))
            if typ == "agent_message" and isinstance(item.get("text"), str):
                self.update("正在回复", item["text"])
            elif typ in TOOLS:
                self.update("工具调用完成" if kind == "item.completed" else TOOLS[typ])


def packet(**values):
    return (json.dumps(values, ensure_ascii=False) + "\n").encode()


class UnsupportedServer(Exception):
    """Only raised before a user turn has been submitted."""


class InteractiveStream(NativeEvents):
    """Keep draining both pipes while the user reviews one or more RPCs."""
    def __init__(self, key, update, review, activity=None):
        super().__init__(key, update, activity)
        self.permission_steps = {}
        self.review, self.requests = review, {}
        self.denied = False
        self.waiting = 1
        self.result = None

    def ask(self, ident, command, cwd, reason, yes, no):
        if ident in self.requests:
            raise ValueError("收到重复的命令审批编号。")
        if (not self.review or not yes or not isinstance(command, str) or not command.strip()
                or not isinstance(cwd, str) or not os.path.isabs(cwd)):
            self.denied = True
            return no
        future = self.review(command, cwd, str(reason or ""))
        self.requests[ident] = (future, yes, no)

    def answers(self):
        for ident, (future, yes, no) in list(self.requests.items()):
            if future.done():
                del self.requests[ident]
                allowed = not future.cancelled() and future.result() is True
                self.denied |= not allowed
                tid = self.permission_steps.pop(ident, None)
                if tid:
                    self.activity.tool(tid, "running" if allowed else "denied")
                yield yes if allowed else no

    def withdraw(self, ident):
        tid = self.permission_steps.pop(ident, None)
        if tid:
            self.activity.tool(tid, "cancelled")
        entry = self.requests.pop(ident, None)
        if entry:
            entry[0].cancel()


class CodexStream(InteractiveStream):
    """One stdio app-server turn, with the same thread ID, model and sandbox as exec."""
    def __init__(self, session, edit, prompt, folder, model, effort, update, review=None, extras=(), full=False):
        if full and not edit:
            raise ValueError("只读阶段不可授予完全访问。")
        super().__init__("codex", update, review if edit and not full else None)
        self.full = full
        self.extras = list(extras)
        self.session, self.edit, self.prompt = session, edit, prompt
        self.folder, self.model, self.effort = str(folder), model, effort
        self.sid = self.turn = self.result = None
        self.final = self.legacy = ""
        self.waiting = 1

    def start(self):
        return packet(id=1, method="initialize", params={
            "clientInfo": {"name": "agentduo", "title": "AgentDuo", "version": "1.5.0"}})

    def response(self, event):
        if event.get("id") != self.waiting or self.waiting is None:
            return
        result = event.get("result")
        if not isinstance(result, dict):
            error = event.get("error") or {}
            if self.waiting == 1 or (self.waiting == 2 and error.get("code") == -32601):
                raise UnsupportedServer()
            raise ValueError("Codex 请求失败：" + str(error.get("message", "无效响应"))[:900])
        if self.waiting == 1:
            self.waiting = 2
            params = {"cwd": self.folder, "sandbox": "workspace-write" if self.edit else "read-only",
                      "approvalPolicy": "never"}
            if self.full:
                params["sandbox"] = "danger-full-access"
            if self.review:
                params.update(approvalPolicy="on-request", approvalsReviewer="user")
            if self.session:
                params["threadId"] = self.session
            if self.model:
                params["model"] = self.model
            method = "thread/resume" if self.session else "thread/start"
            return packet(method="initialized", params={}) + packet(id=2, method=method, params=params)
        if self.waiting == 2:
            self.sid = str(UUID(result["thread"]["id"]))
            if self.session and self.session != self.sid:
                raise ValueError("Codex 会话编号不符，已停止以避免串线。")
            expected = "workspaceWrite" if self.edit else "readOnly"
            if self.full:
                expected = "dangerFullAccess"
            if (result.get("sandbox", {}).get("type") != expected or
                    (self.full and result.get("approvalPolicy", "never") != "never")):
                raise ValueError("Codex 工作区权限与任务不符，已停止发送。")
            params = {"threadId": self.sid, "input": [{"type": "text", "text": self.prompt}]}
            if self.review:
                params.update(approvalPolicy="on-request", approvalsReviewer="user")
            if self.full:
                params.update(sandboxPolicy={"type": "dangerFullAccess"}, approvalPolicy="never")
            elif self.edit:
                # Reset additional roots even when the last extra folder was unchecked.
                params["sandboxPolicy"] = dict(type="workspaceWrite", networkAccess=False,
                                               writableRoots=self.extras)
            if self.effort:
                params["effort"] = self.effort
            self.update("已连接，等待回复")
            self.waiting = 3
            return packet(id=3, method="turn/start", params=params)
        self.waiting = None
        self.turn = result["turn"]["id"]

    def completed(self, item):
        typ = str(item.get("type"))
        if typ == "agentMessage":
            text = item.get("text")
            if isinstance(text, str) and text:
                self.update("正在回复", text)
                if item.get("phase") == "final_answer":
                    self.final = text
                elif not item.get("phase"):
                    self.legacy = text
        elif typ in TOOLS:
            self.update("工具调用完成")

    def feed(self, event):
        method = event.get("method")
        if not method:
            return self.response(event)
        params = event.get("params") or {}
        if "id" in event:
            if method == "item/commandExecution/requestApproval":
                ident = event["id"]
                no = packet(id=ident, result={"decision": "decline"})
                choices = params.get("availableDecisions")
                if (not self.turn or params.get("threadId") != self.sid or params.get("turnId") != self.turn
                        or params.get("kind", "command") != "command" or params.get("networkApprovalContext")
                        or params.get("additionalPermissions") or params.get("environmentId") not in (None, "local")
                        or (choices is not None and "accept" not in choices)):
                    self.denied = True
                    return no
                return self.ask(ident, params.get("command"), params.get("cwd"), params.get("reason"),
                                packet(id=ident, result={"decision": "accept"}), no)
            return packet(id=event["id"], error={"code": -32601, "message": "Unsupported request"})
        if not self.sid or params.get("threadId") != self.sid:
            return
        if method == "serverRequest/resolved":
            return self.withdraw(params.get("requestId"))
        turn = params.get("turn") or {}
        if method == "turn/started" and self.waiting == 3:
            self.turn = turn.get("id")
        if not self.turn or (params.get("turnId") or turn.get("id")) != self.turn:
            return
        item = params.get("item") or {}
        if method == "item/agentMessage/delta":
            self.delta(params.get("itemId"), params.get("delta"))
        elif method == "item/started":
            typ = str(item.get("type"))
            if typ == "reasoning":
                self.update("正在分析")
            elif typ in TOOLS:
                self.update(TOOLS[typ])
            elif typ == "agentMessage":
                self.update("正在回复", "")
        elif method == "item/completed":
            self.completed(item)
        elif method == "turn/completed":
            if turn.get("status") != "completed":
                raise ValueError(str((turn.get("error") or {}).get("message") or "Codex 未完成本轮。"))
            for entry in turn.get("items") or []:
                self.completed(entry)
            answer = self.final or self.legacy
            if not answer.strip():
                raise ValueError("Codex 没有返回完整答复。")
            self.result = (self.sid, answer)


class AntigravityStream(InteractiveStream):
    """ACP v1 for writable desktop turns. Only submit the prompt after configuration."""
    def __init__(self, session, prompt, folder, model, update, review, extras=(), activity=None):
        super().__init__("agy", update, review, activity)
        self.sid, self.prompt, self.folder = session, prompt, str(folder)
        self.model, self.extras = model, list(extras)
        self.tools, self.parts = {}, []

    def send(self, ident, method, **params):
        self.waiting = ident
        return packet(jsonrpc="2.0", id=ident, method=method, params=params)

    def start(self):
        return self.send(1, "initialize", protocolVersion=1, clientCapabilities={},
                         clientInfo={"name": "AgentDuo", "version": "1.5.0"})

    def response(self, event):
        if event.get("id") != self.waiting:
            return
        result = event.get("result")
        if not isinstance(result, dict):
            message = (event.get("error") or {}).get("message") or "无效响应"
            raise ValueError("Antigravity ACP 请求失败：" + str(message)[:1000])
        if self.waiting == 1:
            caps = result.get("agentCapabilities") or {}
            sessions = caps.get("sessionCapabilities") or {}
            params = dict(cwd=self.folder, mcpServers=[])
            if "additionalDirectories" in sessions:
                params["additionalDirectories"] = self.extras
            elif self.extras:
                raise ValueError("当前 Antigravity ACP 不支持多目录，请升级 CLI。")
            method = "session/new"
            if self.sid:
                method = "session/resume" if "resume" in sessions else "session/load"
                params["sessionId"] = self.sid
            return self.send(2, method, **params)
        if self.waiting == 2:
            sid = str(UUID(result.get("sessionId") or self.sid or ""))
            if self.sid and sid != self.sid:
                raise ValueError("Antigravity 会话编号不符，已停止以避免串线。")
            self.sid = sid
            if self.model:
                return self.send(3, "session/set_model", sessionId=sid, modelId=self.model)
        if self.waiting in (2, 3):
            return self.send(4, "session/set_mode", sessionId=self.sid, modeId="accept-edits")
        if self.waiting == 4:
            self.update("已连接，等待回复")
            return self.send(5, "session/prompt", sessionId=self.sid, prompt=[dict(type="text", text=self.prompt)])
        answer = "".join(self.parts)
        if result.get("stopReason") != "end_turn" or not answer.strip():
            raise ValueError("Antigravity 未返回完整答复：" + str(result.get("stopReason")))
        self.result = (self.sid, answer)

    def permission(self, event, params):
        ident = event["id"]
        options = {opt["kind"]: opt["optionId"] for opt in params.get("options", [])
                   if isinstance(opt, dict) and "kind" in opt and isinstance(opt.get("optionId"), str)}

        def outcome(kind):
            choice = {"outcome": "cancelled"}
            if kind in options:
                choice = {"outcome": "selected", "optionId": options[kind]}
            return packet(jsonrpc="2.0", id=ident, result={"outcome": choice})

        hint = params.get("toolCall") or {}
        tool = dict(self.tools.get(hint.get("toolCallId"), {}))
        tool.update({k: v for k, v in hint.items() if v is not None})
        raw = tool.get("rawInput") or {}
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                raw = {}
        if not isinstance(raw, dict):
            raw = {}
        command = raw.get("CommandLine") or raw.get("command") or raw.get("commandLine") or raw.get("command_line")
        if isinstance(command, list) and all(isinstance(arg, str) for arg in command):
            command = shlex.join(command)
        cwd = raw.get("Cwd") or raw.get("cwd") or raw.get("workingDirectory") or raw.get("working_directory") or self.folder
        no = outcome("reject_once")
        if self.waiting != 5 or params.get("sessionId") != self.sid:
            self.denied = True
            return no
        tid = tool.get("toolCallId")
        if self.activity and tid:
            self.activity.tool(tid, "pending", tool.get("kind"), tool.get("title"), raw)
        if (not (tool.get("kind") == "execute" or (not tool.get("kind") and raw.get("CommandLine")))
                or "allow_once" not in options or options.get("allow_once") == options.get("reject_once")):
            self.denied = True
            if self.activity and tid:
                self.activity.tool(tid, "denied")
            return no
        reply = self.ask(ident, command, cwd, raw.get("Description") or tool.get("title"),
                         outcome("allow_once"), no)
        if self.activity and tid:
            if reply is not None:
                self.activity.tool(tid, "denied")
            else:
                self.permission_steps[ident] = tid
        return reply

    def feed(self, event):
        method = event.get("method")
        if not method:
            return self.response(event)
        p = event.get("params") or {}
        if "id" in event:
            if method == "session/request_permission":
                return self.permission(event, p)
            return packet(jsonrpc="2.0", id=event["id"], error={"code": -32601, "message": "Unsupported request"})
        if method in ("$/cancel_request", "$/cancelRequest"):
            return self.withdraw(p.get("requestId", p.get("id")))
        if method != "session/update" or self.waiting != 5 or p.get("sessionId") != self.sid:
            return
        update = p.get("update") or {}
        kind = update.get("sessionUpdate")
        if self.activity:
            self.activity.acp(update)
        if kind == "agent_message_chunk":
            content = update.get("content") or {}
            if content.get("type") == "text" and isinstance(content.get("text"), str):
                self.parts.append(content["text"])
                self.delta("message", content["text"])
        elif kind == "agent_thought_chunk":
            self.update("正在分析")
        elif kind in ("tool_call", "tool_call_update"):
            tid = update.get("toolCallId")
            if tid:
                tool = self.tools.setdefault(tid, {})
                tool.update({k: update[k] for k in ("kind", "title", "rawInput") if update.get(k) is not None})
                if update.get("status") in ("completed", "failed"):
                    self.tools.pop(tid)
            status = {"completed": "工具调用完成", "failed": "工具调用失败", "cancelled": "已取消"}
            label = {"read": "正在读取文件", "edit": "正在修改文件", "execute": "正在处理命令"}
            self.update(status.get(update.get("status")) or
                        label.get(tool.get("kind") if tid else update.get("kind"), "正在使用工具"))


def pump(proc, body, reader, check):
    """Drain both pipes while incrementally writing even very large attachments."""
    rpc = isinstance(reader, InteractiveStream)
    output, diagnostic, line = bytearray(), bytearray(), bytearray()
    pending = bytearray(body)
    with selectors.DefaultSelector() as selector:
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            os.set_blocking(pipe.fileno(), False)
            selector.register(pipe, selectors.EVENT_WRITE if pipe == proc.stdin else selectors.EVENT_READ)
        while selector.get_map():
            check()
            if rpc and not proc.stdin.closed:
                for reply in reader.answers():
                    if not pending:
                        selector.register(proc.stdin, selectors.EVENT_WRITE)
                    pending.extend(reply)
            for key, _ in selector.select(.15):
                pipe = key.fileobj
                if pipe == proc.stdin:
                    check()
                    try:
                        sent = os.write(key.fd, pending[:65536])
                        del pending[:sent]
                    except BlockingIOError:
                        continue
                    except BrokenPipeError:
                        pending.clear()
                        pipe.close()
                    if not pending:
                        selector.unregister(key.fd)
                        if not rpc:
                            pipe.close()
                    continue
                try:
                    chunk = os.read(key.fd, 65536)
                except BlockingIOError:
                    continue
                if not chunk:
                    selector.unregister(pipe)
                    if pipe == proc.stdout and not proc.stdin.closed:
                        if pending:
                            selector.unregister(proc.stdin)
                        proc.stdin.close()
                    continue
                if pipe == proc.stderr:
                    diagnostic.extend(chunk)
                    continue
                if not rpc:
                    output.extend(chunk)
                line.extend(chunk)
                while b"\n" in line:
                    pos = line.index(b"\n")
                    raw = line[:pos]
                    del line[:pos+1]
                    try:
                        event = json.loads(raw)
                    except (ValueError, UnicodeError):
                        continue
                    if not isinstance(event, dict):
                        continue
                    reply = reader.feed(event)
                    if reply:
                        if not pending:
                            selector.register(proc.stdin, selectors.EVENT_WRITE)
                        pending.extend(reply)
                    if rpc and reader.result:
                        return reader.result
        while proc.poll() is None:
            check()
            try:
                proc.wait(timeout=.15)
            except subprocess.TimeoutExpired:
                pass
    if rpc:
        if reader.waiting == 1 and isinstance(reader, CodexStream):
            raise UnsupportedServer()
        name = "Codex" if reader.key == "codex" else "Antigravity ACP"
        raise ValueError(name + " 流式服务在完成前退出，未重复提交任务。请检查本机 CLI 版本及登录。")
    return bytes(output), bytes(diagnostic)
