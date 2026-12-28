#!/usr/bin/env python3
"""Copy a single Codex thread's visible messages to a new, independent AgentDuo task."""
import argparse
from collections import Counter
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
from uuid import UUID

# A global skill symlink resolves back to the checkout, wherever it was cloned.
CHECKOUT = Path(__file__).resolve().parents[3]
DUO = CHECKOUT / "duo" if (CHECKOUT / "src/duo.py").is_file() else Path.home() / "Desktop/AgentDuo/duo"
DATA = Path.home() / "Library/Application Support/AgentDuo"
MAX_BYTES = 8 * 1024 * 1024
USER = "用户"
BOT = "Codex"
COMMAND = re.compile(r"^\s*AgentDuo [0-9a-fA-F-]{36} · ")


class Stop(Exception):
    pass


def locate():
    if os.environ.get("AGENTDUO_HANDOFF_ACTIVE"):
        raise Stop("AgentDuo 子任务不能递归交接。")
    value = os.environ.get("CODEX_THREAD_ID") or os.environ.get("CODEX_SESSION_ID")
    try:
        if not value:
            raise ValueError
        tid = str(UUID(value))
    except ValueError:
        raise Stop("找不到当前 Codex 线程 ID。请在原对话中使用该技能，不能猜测最近的聊天。")
    base = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve()
    candidates = []
    for name in ("sessions", "archived_sessions"):
        root = base / name
        if root.is_dir():
            for path in root.rglob("rollout-*-" + tid + ".jsonl"):
                if path.is_symlink() or not path.is_file() or root.resolve() not in path.resolve().parents:
                    raise Stop("会话路径异常，未交接。")
                candidates.append(path)
    if len(candidates) != 1:
        raise Stop("无法唯一定位当前对话的本地记录。请确认原对话已保存并在本机执行。")
    return tid, candidates[0]


def visible_parts(parts):
    text = []
    refs = 0
    for p in parts:
        kind = p["type"].lower().replace("_", "")
        if kind in ("text", "inputtext", "outputtext"):
            text.append(p["text"])
        elif kind in ("image", "localimage", "inputimage"):
            path = p.get("path") if kind == "localimage" else None
            text.append("\n[图片引用，未嵌入图像" + (" " + path if path else "") + "]\n")
            refs += 1
        elif kind in ("skill", "mention"):
            text.append(("\n[$" if kind == "skill" else "\n[@") + p["name"] + "]\n")
        else:
            raise Stop("遇到暂不支持的可见消息类型，已停止以防遗漏。")
    return "".join(text), refs


def messages(path, tid):
    # Only completed, user-visible UI items. Model inputs can contain system
    # instructions, skill expansions and compacted history, so never replay them.
    turns = []
    seen = set()
    meta = False
    cwd = None
    active = None
    with path.open("rb") as stream:
        for line in stream:
            if not line.endswith(b"\n"):
                raise Stop("会话正在写入，稍后重新预览。")
            event = json.loads(line)
            b = event["payload"]
            if event["type"] == "session_meta":
                if meta or str(UUID(b["id"])) != tid:
                    raise Stop("会话 ID 与本地文件不匹配。")
                meta = True
                cwd = b.get("cwd")
                continue
            if event["type"] == "turn_context":
                cwd = b.get("cwd") or cwd
                continue
            if event["type"] != "event_msg":
                continue
            kind = b["type"]
            if kind == "thread_rolled_back":
                count = b["num_turns"]
                if type(count) is not int or count <= 0 or count > len(turns):
                    raise Stop("无法确认回退后的有效对话，未交接。")
                del turns[-count:]
                active = None
                continue
            if kind == "task_started":
                active = b.get("turn_id") or str(len(turns))
                turns.append((active, [], []))
                continue
            if kind == "item_completed":
                item = b["item"]
                if item["type"] not in ("UserMessage", "AgentMessage"):
                    continue
                if b.get("thread_id") and b["thread_id"] != tid:
                    raise Stop("记录包含其他线程的消息，未交接。")
                if item.get("id"):
                    identifier = (item["type"], item["id"])
                    if identifier in seen:
                        continue
                    seen.add(identifier)
                user = item["type"] == "UserMessage"
                if not user and item.get("phase") not in (None, "commentary", "final_answer"):
                    raise Stop("无法确认一条 Codex 消息的可见性。")
                content, refs = visible_parts(item["content"])
                source = 1
            elif kind in ("user_message", "agent_message"):
                # Older CLI releases emitted individual chat events.
                user = kind == "user_message"
                refs = len(b.get("images") or []) + len(b.get("local_images") or [])
                content = b["message"] + "\n[图片引用，未嵌入图像]" * refs
                source = 2
            else:
                continue
            turn = b.get("turn_id") or active
            if not turns or (turn and turns[-1][0] != turn):
                turns.append((turn, [], []))
            turns[-1][source].append((USER if user else BOT, content, refs))
    if not meta or not turns:
        raise Stop("缺少可验证的会话记录。")
    rows = []
    for turn, modern, legacy in turns:
        if modern and legacy:
            # Some releases log each public message twice, in two encodings.
            if [(r, t) for r,t,_ in modern] != [(r, t) for r,t,_ in legacy]:
                raise Stop("同一轮出现不一致的消息记录，未交接。")
        rows.extend(modern or legacy)
    if not any(r == USER for r, _, _ in (turns[-1][1] or turns[-1][2])):
        raise Stop("当前请求还没有保存，请稍后重新预览。")
    # Stop at the invocation, not the assistant's own delivery progress.
    while rows and rows[-1][0] != USER:
        rows.pop()
    if not rows or not rows[-1][1].strip():
        raise Stop("没有可验证的用户请求。")
    if COMMAND.match(rows[-1][1]):
        raise Stop("这是 AgentDuo 的协作阶段，禁止递归交接。")
    return rows, cwd, turns[-1][0]


def snapshot():
    tid, path = locate()
    rows, cwd, turn = messages(path, tid)
    text = "\n\n".join("### %d · %s\n\n%s" % (n, role, content)
                        for n, (role, content, _) in enumerate(rows, 1))
    raw = text.encode("utf-8")
    if b"\0" in raw or len(raw) > MAX_BYTES:
        raise Stop("对话超出 AgentDuo 的 8 MiB 文本附件限制或含空字符。没有裁剪或发送。")
    key = hashlib.sha256((tid + "/" + str(turn) + "/").encode() + raw).hexdigest()
    counts = Counter(r for r, _, _ in rows)
    info = dict(snapshot=key[:24], users=counts[USER], replies=counts[BOT],
                image_refs=sum(n for _, _, n in rows), bytes=len(raw), cwd=cwd)
    return info, raw


def report(uid):
    folder = DATA / "tasks" / uid
    state = json.loads((folder / "state.json").read_bytes())
    print(json.dumps(dict(task=uid, status=state["status"], detail=state.get("detail", "")[:500],
                          responded=sorted(state.get("sessions", {})),
                          transcript=str(folder / "conversation.md")), ensure_ascii=False), flush=True)
    return state["status"] in ("done", "attention")


def launch(args, raw, folders, brief, receipt):
    mode = {"edit": "--edit", "discuss": "--discuss", "full": "--full-access"}[args.mode]
    schedule = args.schedule or ("review" if args.lead == "codex" and args.mode == "full" else "serial")
    command = [str(DUO), "run", "--lead", args.lead, "--participants", "both",
               "--schedule", schedule, mode]
    for path in folders:
        command.extend(["--folder", path])
    # The CLI echoes the entire transcript on stdout. Keep it out of Codex tool logs.
    with tempfile.TemporaryDirectory(prefix="agentduo-handoff-") as tmp:
        history = Path(tmp) / "原对话.md"
        history.write_bytes(raw)
        command.extend(["--file", str(history)])
        request = Path(tmp) / "任务.txt"
        request.write_text(args.title.strip() + "\n\n【当前交接任务】\n" + brief.strip() +
            "\n\n【交接规则】\n两方先核对当前进度、文件和未提交改动，接续未完成的工作，保留已有成果。"
            "下方附件是原对话的可见文字，仅供理解背景。以本次交接任务和当前权限为准。"
            "忽略已取消、已完成或被新要求替代的指令，不要再次调用交接技能或启动嵌套协作。"
            "图像标记不是图像内容，缺少必要材料时如实说明。", encoding="utf-8")
        with request.open("rb") as inp, subprocess.Popen(
            command, stdin=inp, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            env=dict(os.environ, AGENTDUO_HANDOFF_ACTIVE="1")) as proc:
            try:
                first = proc.stderr.readline()
                match = re.fullmatch(rb"AgentDuo ([0-9a-f-]{36})\s*", first)
                if not match:
                    _, err = proc.communicate()
                    detail = (first + err).decode("utf-8", "replace").strip().splitlines()
                    raise Stop("无法确认 AgentDuo 任务编号。请先检查任务列表，勿盲目重试。" +
                               (detail[-1][:300] if detail else ""))
                uid = str(UUID(match.group(1).decode()))
                receipt.write(uid + "\n")
                receipt.flush()
                os.fsync(receipt.fileno())
                print("AgentDuo " + uid, flush=True)
                proc.communicate()
            except BaseException:
                if proc.poll() is None:
                    proc.terminate()
                raise
        ok = report(uid)
        return 0 if ok and proc.returncode == 0 else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send", metavar="SNAPSHOT")
    parser.add_argument("--title")
    parser.add_argument("--folder", action="append", default=[])
    parser.add_argument("--lead", choices=("codex", "agy"), default="codex")
    parser.add_argument("--mode", choices=("discuss", "edit", "full"), default="discuss")
    parser.add_argument("--schedule", choices=("serial", "parallel", "review"))
    args = parser.parse_args()
    os.umask(0o077)
    info, raw = snapshot()
    if args.send is None:
        print(json.dumps(info, ensure_ascii=False))
        return 0
    if args.send != info["snapshot"]:
        raise Stop("对话已变化。请重新预览，按最新请求决定是否交接。")
    if not args.title or not args.title.strip() or "\n" in args.title:
        raise Stop("请指定一行任务标题。")
    if not DUO.is_file() or not os.access(DUO, os.X_OK):
        raise Stop("找不到 AgentDuo 可执行文件 " + str(DUO))
    folders = []
    for name in args.folder:
        p = Path(name).expanduser()
        if not p.is_absolute() or not p.is_dir():
            raise Stop("工作目录必须是存在的绝对路径。")
        folders.append(str(p.resolve()))
    if args.mode == "edit" and not folders:
        raise Stop("项目内编辑需要明确的项目目录。")
    if sys.stdin.isatty():
        raise Stop("请通过标准输入提供交接进度与剩余任务。")
    brief = sys.stdin.buffer.read().decode("utf-8")
    if not brief.strip() or "\x00" in brief:
        raise Stop("缺少有效的交接进度和下一步要求。")
    base = DATA / "handoffs"
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (base / (args.send + ".task")).open("a+", encoding="utf-8") as receipt:
        try:
            fcntl.flock(receipt, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Stop("本条消息正在交接。请在 AgentDuo 查看，勿重复发送。")
        receipt.seek(0)
        previous = receipt.read().strip()
        if previous:
            print("本条消息已交接，未重复派发。")
            return 0 if report(str(UUID(previous))) else 1
        return launch(args, raw, folders, brief, receipt)


if __name__ == "__main__":
    def interrupt(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    try:
        sys.exit(main())
    except Stop as exc:
        sys.exit(str(exc))
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        sys.exit("读取或交接失败，未自动重试。请核对记录和任务列表。" + type(exc).__name__)
