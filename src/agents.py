"""Native CLI adapters. Only public responses enter the shared transcript."""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import time
from uuid import UUID
from live import AntigravityStream, CodexStream, InteractiveStream, NativeEvents, UnsupportedServer, pump

NAMES = {"codex": "Codex", "agy": "Antigravity"}
DEFAULT_SETTINGS = {
    "codex": {"model": "gpt-6.3-astra", "effort": "xhigh"},
    "agy": {"model": "gemini-4-neon", "effort": "high"},
}
ROOT = Path(__file__).resolve().parents[1]
CODEX_MAC = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"


def executable(key):
    choices = ([ROOT / "bin/agy"] if key == "agy" else
               [CODEX_MAC, "/Applications/Codex.app/Contents/Resources/codex"])
    choices += [Path.home() / ".local/bin" / key, "/opt/homebrew/bin/" + key,
                "/usr/local/bin/" + key, shutil.which(key)]
    for p in choices:
        if p and Path(p).is_file() and os.access(p, os.X_OK):
            return str(Path(p).absolute())
    raise ValueError("没有找到 " + NAMES[key] + " CLI。")


def environment():
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CODEX_", "DUO_"))}
    env["PATH"] = os.pathsep.join([env.get("PATH", ""), "/opt/homebrew/bin", "/usr/local/bin",
                                  str(Path.home() / ".local/bin"), "/usr/bin", "/bin"])
    return env


def health(key):
    try:
        argv = [executable(key), "login", "status" if key == "codex" else "--status"]
        result = subprocess.run(argv, cwd=Path.home(), env=environment(), timeout=25,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                stdin=subprocess.DEVNULL)
        return {0: "ready", 1: "login"}.get(result.returncode, "unavailable")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return "unavailable"


MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}")
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra", "persistent")


def codex_options(data):
    rows = data.get("models") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return []
    choices = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("visibility", "list") != "list":
            continue
        mid, label = row.get("slug"), row.get("display_name")
        if not isinstance(mid, str) or not MODEL_ID.fullmatch(mid):
            continue
        choice = {"id": mid, "name": (label.strip() or mid) if isinstance(label, str) else mid}
        levels = row.get("supported_reasoning_levels")
        if isinstance(levels, list):
            supported = [item.get("effort") if isinstance(item, dict) else item for item in levels]
            choice["efforts"] = [level for level in EFFORTS if level in supported]
        choices[mid] = choice
    return list(choices.values())


def agy_options(text):
    # Only group an exact matching ID and label suffix. Orchestrator (Neon)
    # and other model names with parentheses are individual models.
    choices = {}
    for line in text.splitlines():
        mid, sep, label = line.partition("\t")
        if not sep or not MODEL_ID.fullmatch(mid):
            continue
        label = label.strip() or mid
        base, _, level = mid.rpartition("-")
        name, _, suffix = label.rpartition(" (")
        if base and name and level in EFFORTS and suffix.lower() == level + ")":
            choice = choices.setdefault(base, {"id": base, "name": name, "requiresEffort": True})
            levels = choice.setdefault("efforts", [])
            if level not in levels:
                levels.append(level)
        else:
            choice = choices.setdefault(mid, {"id": mid, "name": label})
            choice.pop("requiresEffort", None)
    return list(choices.values())


def model_options(key):
    """Expose only model names, IDs and their supported reasoning levels."""
    args = ["debug", "models"] if key == "codex" else ["models"]
    try:
        result = subprocess.run([executable(key), *args], cwd=Path.home(), env=environment(),
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=20, check=True)
        if key == "codex":
            return codex_options(json.loads(result.stdout))
        return agy_options(result.stdout.decode())
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def model_flags(key, model, effort=""):
    if effort and (effort not in EFFORTS or (key == "agy" and not model)):
        raise ValueError("思考强度无效。")
    if key == "agy" and effort:
        # Inverse of agy_options for a listed variant. Bare IDs are unchanged.
        return ["--model", model + "-" + effort]
    flags = ["--model", model] if model else []
    if key == "codex" and effort:
        flags.extend(["-c", 'model_reasoning_effort="' + effort + '"'])
    return flags


def agy_settings(edit):
    denied = ["mcp(*)", "execute_url(*)", "read_url(*)", "download_url(*)"]
    if not edit:
        denied.extend(["command(*)", "write_file(*)"])
    settings = {"permissions": {"deny": denied}}
    if not edit:
        settings["agentMode"] = ""
    return json.dumps(settings)


def arguments(key, session, edit, prompt, model="", effort="", extras=(), full=False):
    if full and not edit:
        raise ValueError("只读阶段不可授予完全访问。")
    exe = executable(key)
    override = model_flags(key, model, effort)
    if key == "codex":
        cmd = [exe, "exec", "--json", "--skip-git-repo-check"]
        if full:
            cmd.extend(["--sandbox", "danger-full-access", "-c", 'approval_policy="never"'])
        else:
            cmd.extend(["--sandbox", "workspace-write" if edit else "read-only"])
        if edit and not full:
            for folder in extras:
                cmd.extend(["--add-dir", str(folder)])
        cmd.extend(["resume", *override, session] if session else override)
        return cmd + ["-"], prompt.encode()
    cmd = [exe, "--input-format", "stream-json", "--output-format", "stream-json",
           "--disable-slash-commands"]
    if full:
        # Per-process settings only. Auto mode would re-enable the terminal sandbox.
        settings = {"agentMode": "", "enableTerminalSandbox": False}
        cmd.extend(["--dangerously-skip-permissions", "--settings", json.dumps(settings)])
    else:
        cmd.extend(["--sandbox", "--settings", agy_settings(edit)])
    cmd.extend(override)
    for folder in extras:
        cmd.extend(["--add-dir", str(folder)])
    if edit and not full:
        cmd.extend(["--mode", "accept-edits"])
    if session:
        cmd.extend(["--conversation", session])
    line = {"event": "user", "message": {"content": prompt}}
    return cmd, (json.dumps(line, ensure_ascii=False) + "\n").encode()


def events(output):
    """CLI progress banners can share stdout with the line-delimited events."""
    for line in output.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(event, dict):
            yield event


def failure_detail(output, diagnostic):
    details = []
    for event in events(output):
        error = event.get("error")
        if isinstance(event.get("result"), dict):
            error = event["result"].get("error", error)
        if error:
            details.append(str(error)[-600:])
    stderr = diagnostic.decode(errors="replace").strip()
    if stderr:
        details.append(stderr[-1200:])
    if not details:
        # Do not echo model/tool event payloads from a truncated stream.
        plain = [line for line in output.splitlines() if not line.lstrip().startswith((b"{", b"["))]
        details.append(b"\n".join(plain)[-800:].decode(errors="replace").strip())
    return "\n".join(details).strip()


def parse(key, output, session):
    sid, answer, success = None, "", False
    legacy_answer = ""
    for event in events(output):
        if key == "agy" and event.get("event") == "result":
            entry = event.get("result")
            if not isinstance(entry, dict):
                raise ValueError("Antigravity 返回了无效的结果对象。")
            if success:
                raise ValueError("收到多份结果，无法确认本轮回复。")
            sid = entry.get("conversation_id")
            if entry.get("status") != "SUCCESS":
                raise ValueError(str(entry.get("error") or "反重力未完成本轮。"))
            answer, success = entry.get("response"), True
        if key == "codex":
            kind = event.get("type")
            if kind == "thread.started":
                if sid is not None:
                    raise ValueError("本轮收到了多个 Codex 会话编号。")
                sid = event.get("thread_id")
            elif kind == "item.completed":
                item = event.get("item")
                if isinstance(item, dict) and item.get("type") == "agent_message":
                    if item.get("phase") == "final_answer":
                        answer = item.get("text")
                    elif not item.get("phase"):
                        legacy_answer = item.get("text")
            elif kind == "turn.failed":
                raise ValueError(str(event.get("error", "Codex 执行失败。")))
            elif kind == "turn.completed":
                success = True
    if key == "codex" and not answer:
        answer = legacy_answer
    if not success or not sid or not isinstance(answer, str) or not answer.strip():
        raise ValueError("没有收到完整答复或会话编号。请检查 CLI 连接及账号配额。")
    try:
        sid = str(UUID(str(sid)))
    except ValueError as exc:
        raise ValueError(f"{NAMES[key]} 返回了无效的会话编号。") from exc
    if session and sid != session:
        raise ValueError("会话编号不符，已停止以避免串线。")
    return sid, answer


class Cancelled(Exception):
    pass


def stop_process(proc):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
            proc.wait(timeout=2)
            return
        except ProcessLookupError:
            return
        except subprocess.TimeoutExpired:
            continue


def command_denied(output, diagnostic):
    if b'auto-denied' in diagnostic and b'"command"' in diagnostic:
        return True
    if b'permission check failed for command' not in output:
        return False
    for event in events(output):
        step = event.get("step_update")
        if isinstance(step, dict) and step.get("tool_name") == "run_command":
            info = step.get("tool_info")
            if isinstance(info, dict) and "permission check failed for command" in str(info.get("error")):
                return True
    return False


def decode_run(key, session, returncode, output, diagnostic, notice=None):
    if returncode:
        detail = failure_detail(output, diagnostic)
        raise ValueError(f"{NAMES[key]} CLI 退出码 {returncode}" + (f"\n{detail}" if detail else ""))
    denied = key == "agy" and command_denied(output, diagnostic)
    warning = "Antigravity 未获准执行终端命令。相关验证可能未完成，请核对实际测试结果。"
    try:
        result = parse(key, output, session)
    except ValueError as exc:
        if denied:
            # A denied command can precede a different terminal error.
            raise ValueError(f"{exc}\n{warning}") from exc
        detail = failure_detail(output, diagnostic)
        if detail and detail not in str(exc):
            raise ValueError(f"{exc}\n{detail}") from exc
        raise
    if denied and notice:
        notice(warning)
    return result


def invoke(key, session, edit, prompt, folder, stop, notice=None, model="", effort="", progress=None,
           extras=(), review=None, full=False, activity=None):
    if stop.is_set():
        raise Cancelled()
    limit = time.monotonic() + (1800 if edit else 900)

    def run(cmd, body, reader):
        startup = time.monotonic() + (45 if isinstance(reader, AntigravityStream) else 12)

        def check():
            if stop.is_set():
                raise Cancelled()
            if time.monotonic() > limit:
                raise TimeoutError("本轮等待超时，已停止调用。")
            if isinstance(reader, CodexStream) and reader.waiting == 1 and time.monotonic() > startup:
                raise UnsupportedServer()
            if isinstance(reader, AntigravityStream) and reader.waiting < 5 and time.monotonic() > startup:
                raise TimeoutError("Antigravity ACP 连接超时，未发送本轮任务。")

        check()
        with subprocess.Popen(cmd, cwd=folder, env=environment(), stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              start_new_session=True, bufsize=0) as proc:
            try:
                result = pump(proc, body, reader, check)
                if isinstance(reader, InteractiveStream):
                    if reader.denied and notice:
                        notice(NAMES[key] + " 有操作未获批准，请核对验证结果。")
                    proc.stdin.close()
                    try:
                        proc.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        pass
                    return result
                return decode_run(key, session, proc.returncode, *result, notice=notice)
            finally:
                if proc.poll() is None:
                    stop_process(proc)

    if progress and edit and review and not full and key == "agy":
        chosen = model_flags(key, model, effort)
        server = AntigravityStream(session, prompt, folder, chosen[-1] if chosen else "", progress, review, extras, activity)
        # --settings is a root flag, not an acp subcommand flag.
        cmd = [executable(key), "--settings", agy_settings(True), "acp", "--sandbox"]
        return run(cmd, server.start(), server)
    if progress and key == "codex":
        server = CodexStream(session, edit, prompt, folder, model, effort, progress, review, extras, full)
        try:
            return run([executable(key), "app-server", "--listen", "stdio://"], server.start(), server)
        except UnsupportedServer:
            if full:
                raise ValueError("Codex 无法启动完全访问会话。请检查或更新 Codex CLI，任务未发送。")
            if edit and review:
                raise ValueError("当前 Codex 无法启动交互审批。请检查或更新 Codex CLI，任务未发送。")
            progress("使用兼容模式，按步骤更新")
    cmd, body = arguments(key, session, edit, prompt, model, effort, extras, full)
    return run(cmd, body, NativeEvents(key, progress or (lambda *args: None), activity))
