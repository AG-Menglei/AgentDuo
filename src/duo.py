"""Native app JSON bridge and command-line entry for either workspace skill."""
import argparse
import io
from itertools import islice
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
from uuid import uuid4

from agents import DEFAULT_SETTINGS, health, model_options, NAMES
from evidence import open_output
from live import Preview
from remote import MobileService
from room import (Discussion, make_job, read, listing, directory, cli_resume, pending_history,
                  MODES, SCHEDULES, SAMPLE, manuscript)

write_lock = threading.Lock()


def emit(msg):
    with write_lock:
        print(json.dumps(msg, ensure_ascii=False), flush=True)


def probe(status=None):
    # ThreadPoolExecutor joins all its workers at interpreter shutdown, even
    # when the parent probe is a daemon. A pending login check must not block quit.
    result = {}
    def check(key):
        result[key] = health(key)
    workers = [threading.Thread(target=check, args=(k,), daemon=True) for k in NAMES]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    if status is not None:
        status.update(result)
    emit({"type": "health", "agents": result})


def send_models(key, catalogs):
    rows = model_options(key)
    # The default Codex model may depend on the working directory or session.
    # Only offer levels shared by all listed models when no model is pinned.
    common = []
    if key == "codex" and rows:
        common = [level for level in rows[0].get("efforts", [])
                  if all(level in row.get("efforts", []) for row in rows)]
    if rows:
        by_id = {row["id"]: row for row in rows}
        by_id[""] = {"efforts": common}
        catalogs[key] = by_id
    emit({"type": "models", "key": key, "options": rows, "defaultEfforts": common})


def check_efforts(data, catalogs, previous):
    for key in data["participants"]:
        level = data["efforts"][key]
        mid = data["models"][key]
        row = catalogs.get(key, {}).get(mid)
        if row is None:
            # The catalog can be loading or offline when the user sends.
            if key not in catalogs and DEFAULT_SETTINGS[key] == {"model": mid, "effort": level}:
                continue
            # A saved selection can still be reused if catalog refresh failed.
            if not level or (previous.get("models", {}).get(key) == mid and
                             previous.get("efforts", {}).get(key) == level):
                continue
        elif level in row.get("efforts", []) or (not level and not row.get("requiresEffort")):
            continue
        raise ValueError(NAMES[key] + " 的模型与思考强度不匹配，请刷新后重新选择。")


def get_state(uid, raw=False):
    d = read(uid)
    if d["status"] == "running" and d.get("executor") and d["exchanges"]:
        d["activeMode"] = d["exchanges"][-1]["mode"]
    d["pendingHistory"] = [key for key in NAMES if pending_history(d, key)]
    # Keep local execution details out of messages shared with either CLI.
    for rec in d["exchanges"]:
        key = rec.get("activityId")
        if not isinstance(key, str) or len(key) != 32 or not all(c in "0123456789abcdef" for c in key):
            continue
        try:
            steps = json.loads((directory(uid) / f"activity-{key}.json").read_bytes())
        except (OSError, ValueError):
            continue
        if isinstance(steps, list) and steps:
            d.setdefault("activities", {})[key] = steps
            if not raw and rec.get("error"):
                d["messages"].append(dict(who="agy", stage=rec["stage"], time=rec["finished"],
                                          text="", activityId=key, activityOnly=True))
    if d.get("activities") and not raw:
        d["messages"].sort(key=lambda msg: msg["time"])
    if not raw:
        d.pop("exchanges")
    if "agy" in d["sessions"]:
        try:
            d["resume"] = cli_resume(d)
        except ValueError:
            pass
    d["transcript"] = str(directory(uid) / "conversation.md")
    return d


def markdown_export(uid):
    """Snapshot one saved conversation. Only the native save panel picks a destination."""
    data = read(uid)
    name = re.sub(r'[/\\:*?"<>|\x00-\x1f\x7f]+', "-", data["title"])
    name = re.sub(r"\.md$", "", name.strip(), flags=re.I)
    # Leave space for the suffix and for filesystem normalization of Unicode.
    name = name.encode("utf-8")[:180].decode("utf-8", "ignore").strip(" .-")
    return {"type": "markdownExport", "filename": (name or "AgentDuo 对话") + ".md",
            "text": manuscript(data, export=True)}


def linked_file(folder, name, extras=()):
    """Locate an existing file in this task's folder, never execute it."""
    if not isinstance(name, str) or not name or "\0" in name:
        raise ValueError("文件链接无效。")
    base = Path(folder).resolve()
    path = (base / name).resolve()
    if not any(path.is_relative_to(root) for root in (base, *extras)) or not path.exists():
        raise ValueError("此链接不在任务目录内，或文件已移走。")
    return path


def preview_lines(folder, name, start, end, extras=()):
    """Read the referenced lines plus context, only on a user click."""
    if type(start) is not int or type(end) is not int or not 1 <= start <= end <= 2**31-1:
        raise ValueError("行号范围无效。")
    path = linked_file(folder, name, extras)
    base = next(p for p in (Path(folder).resolve(), *map(Path, extras)) if path.is_relative_to(p))
    if not path.is_file():
        raise ValueError("此链接未指向普通文件。")
    rel = path.relative_to(base)
    result = dict(path=str(path if extras else rel), start=start, end=end)
    first = max(1, start - 3)
    try:
        with open_output(base, rel) as raw:
            if os.fstat(raw.fileno()).st_size > 32 * 1024 * 1024 or end - start >= 2000:
                return dict(result, notice="文件或引用范围较大，请在 Finder 中查看。")
            with io.TextIOWrapper(raw, encoding="utf-8-sig") as text:
                lines = [line.rstrip("\n") for line in islice(text, first-1, end+3)]
        if any("\0" in line for line in lines) or sum(map(len, lines)) > 512 * 1024:
            return dict(result, notice="此内容不适合文本预览，请在 Finder 中查看。")
    except UnicodeDecodeError:
        return dict(result, notice="此文件并非 UTF-8 文本，请在 Finder 中查看。")
    if first + len(lines) <= end:
        return dict(result, notice="当前文件已没有完整的引用行，内容可能已变更。")
    return dict(result, first=first, lines=lines)


class TaskController:
    """Exactly one live runner is shared by the window and its paired devices."""
    def __init__(self):
        self.lock = threading.RLock()
        self.active = self.worker = self.run_id = None
        self.catalogs = {}
        self.health = {}

    def running(self):
        return self.active if self.worker and self.worker.is_alive() else None

    def execute(self, req):
        # Callers hold lock through authorization, version check and dispatch.
        op, uid = req["op"], req.get("id")
        active = self.active
        busy = self.running() is not None
        if op == "start":
            if busy:
                raise ValueError("请等待当前任务结束或先停止任务。")
            previous = read(uid) if uid else {}
            if uid and previous["updated"] != req.get("version"):
                raise ValueError("任务已有新进展，请查看最新记录后再提交。")
            if not isinstance(req.get("mode"), str) or req["mode"] not in MODES:
                raise ValueError("请重新选择工作权限。")
            d = make_job(req["body"], req["chair"], req["mode"], req.get("folder", ""),
                         req.get("files", []), uid, models=req.get("models"),
                         efforts=req.get("efforts"), participants=req.get("participants"),
                         share_history=req.get("shareHistory", False), folders=req.get("folders"),
                         schedule=req.get("schedule"), executor=req.get("executor"))
            if d["mode"] == "full":
                # Never transfer a previous executor's consent to a newly chosen writer.
                granted = d.get("fullAccessAgents", []) if previous.get("mode") == "full" else []
                writers = [d["executor"]] if d.get("executor") else d["participants"]
                if any(k not in granted for k in writers) and req.get("confirmFull") is not True:
                    raise ValueError("请先确认本轮参与者的完全访问权限。")
                d["fullAccessAgents"] = [k for k in NAMES if k in granted or k in writers]
            check_efforts(d, self.catalogs, previous)
            active = Discussion(d, live=Preview()) if req.get("live") else Discussion(d)
            uid = d["id"]
            worker = threading.Thread(target=active.run, daemon=True)
            worker.start()
            self.run_id = uuid4().hex
            self.active, self.worker = active, worker
        elif op == "stop":
            if not busy or active.d["id"] != uid:
                raise ValueError("只能停止这台 Mac 当前正在执行的任务。")
            active.stop.set()
        elif op == "approve":
            if (not busy or uid != active.d["id"] or active.stop.is_set() or
                    active.d["mode"] != "edit" or not active.live):
                raise ValueError("该审批已失效。")
            active.live.answer(req.get("token"), req.get("allow"))
            return uid
        else:
            raise ValueError("未知操作")
        return uid


def bridge():
    tasks = TaskController()
    mobile = MobileService(tasks, emit)
    last = None
    checking = None
    catalogs = tasks.catalogs
    fetching = {}
    os.chdir(Path.home())
    try:
        for line in sys.stdin:
            try:
                req = json.loads(line)
                op = req["op"]
                uid = req.get("id")
                if op == "mobile":
                    mobile.dispatch(req)
                    continue
                with tasks.lock:
                    active, worker = tasks.active, tasks.worker
                    busy = tasks.running() is not None
                if op == "live":
                    # Read only the coalesced in-memory preview between durable phase changes.
                    if (busy and active.live and uid == active.d["id"] and
                            active.d["status"] == "running" and active.d["updated"] == req.get("version")):
                        preview = active.live.snapshot(req.get("revision"))
                        if preview["revision"] != req.get("revision"):
                            emit({"type": "live", "id": uid, "version": req["version"], **preview})
                        continue
                    op = "poll"
                if op == "health":
                    if not checking or not checking.is_alive():
                        checking = threading.Thread(target=probe, args=(tasks.health,), daemon=True)
                        checking.start()
                    continue
                if op == "models" and req.get("key") in NAMES:
                    key = req["key"]
                    if key not in fetching or not fetching[key].is_alive():
                        fetching[key] = threading.Thread(target=send_models, args=(key, catalogs), daemon=True)
                        fetching[key].start()
                    continue
                if op in ("start", "stop", "approve"):
                    with tasks.lock:
                        uid = tasks.execute(req)
                        active, worker = tasks.active, tasks.worker
                    last = None
                    if op == "approve":
                        continue
                elif op == "exportMarkdown":
                    try:
                        emit(markdown_export(uid))
                    except FileNotFoundError:
                        emit({"type": "exportResult", "error": "找不到对话记录，请重新选择任务。"})
                    except (OSError, ValueError, KeyError, TypeError):
                        emit({"type": "exportResult", "error": "无法读取对话，请检查本机任务记录。"})
                    continue
                elif op == "previewFile":
                    data = read(uid)
                    preview = preview_lines(data["folder"], req.get("path"), req.get("start"), req.get("end"),
                                            data["folders"][1:])
                    emit({"type":"filePreview", "id":uid, **preview})
                    continue
                elif op == "revealFile":
                    data = read(uid)
                    path = linked_file(data["folder"], req.get("path"), data["folders"][1:])
                    subprocess.Popen(["/usr/bin/open", "-R", str(path)], stdout=subprocess.DEVNULL)
                    continue
                elif op == "reveal":
                    path = directory(uid) / ("state.json" if req.get("raw") else "conversation.md")
                    if path.is_file():
                        subprocess.Popen(["/usr/bin/open", "-R", str(path)], stdout=subprocess.DEVNULL)
                    continue
                elif op == "codex":
                    from uuid import UUID
                    sid = UUID(read(uid)["sessions"]["codex"])
                    subprocess.Popen(["/usr/bin/open", "codex://threads/" + str(sid)],
                                     stdout=subprocess.DEVNULL)
                    continue
                elif op not in ("poll", "get"):
                    raise ValueError("未知请求。")
                rows = listing()
                removed = None
                if uid and uid != SAMPLE and not any(r["id"] == uid for r in rows):
                    removed = uid
                    uid = None
                aid = active.d["id"] if worker and worker.is_alive() else None
                raw = bool(req.get("raw"))
                awaiting = aid if aid and active.live and active.live.awaiting() else None
                stamp = (uid, removed, raw, rows, aid, awaiting)
                if op == "poll" and stamp == last:
                    continue
                try:
                    task = get_state(uid, raw) if uid else None
                except FileNotFoundError:
                    # The directory can disappear after we built the sidebar.
                    task, removed = None, uid
                    rows = [r for r in rows if r["id"] != uid]
                if task and task["status"] == "running" and aid == uid and active.live:
                    task["live"] = active.live.snapshot()
                emit({"type": "state", "rows": rows, "active": aid, "removed": removed, "awaiting": awaiting,
                      "defaults": DEFAULT_SETTINGS,
                      "task": task, "started": op == "start" and task is not None})
                last = stamp
            except Exception as exc:
                emit({"type": "error", "message": str(exc)})
    finally:
        mobile.close()
        active, worker = tasks.active, tasks.worker
        if worker and worker.is_alive():
            active.stop.set()
            worker.join(timeout=8)


def cli():
    p = argparse.ArgumentParser(description="AgentDuo 本地协作")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    sub.add_parser("check")
    sub.add_parser("bridge")
    show = sub.add_parser("show")
    show.add_argument("id")
    show.add_argument("--raw", action="store_true")
    run = sub.add_parser("run")
    run.add_argument("--lead", choices=NAMES)
    run.add_argument("--participants", choices=["both", *NAMES],
                     help="both 双方协作，codex 或 agy 单独回答。追问默认沿用上轮。")
    run.add_argument("--share-history", action="store_true",
                     help="将对方未收到的单聊原文（包括附件）补发给本轮参与者")
    run.add_argument("--folder", action="append", help="可重复指定工作目录，第一个是项目主目录")
    run.add_argument("--file", action="append", default=[])
    access = run.add_mutually_exclusive_group()
    access.add_argument("--discuss", dest="mode", action="store_const", const="discuss", help="只读分析")
    access.add_argument("--edit", dest="mode", action="store_const", const="edit", help="项目内编辑")
    access.add_argument("--full-access", dest="mode", action="store_const", const="full",
                        help="完全访问，执行者可在沙盒外运行命令，无逐条审批。review 仅授权执行人")
    run.add_argument("--schedule", choices=SCHEDULES, help="review 指定一位执行人，其他参与者只读复核。也可并行或串行")
    run.add_argument("--executor", choices=NAMES, help="指定唯一执行人，隐含 --schedule review，追问可以更换")
    run.add_argument("--continue-id")
    args = p.parse_args()
    if args.command == "bridge":
        return bridge()
    if args.command == "check":
        return probe()
    if args.command == "list":
        for row in listing():
            print(row["id"], row["status"], row["title"])
        return
    if args.command == "show":
        d = read(args.id)
        print(json.dumps(d, ensure_ascii=False, indent=2) if args.raw else manuscript(d))
        return
    body = sys.stdin.buffer.read().decode("utf-8")
    previous = read(args.continue_id) if args.continue_id else {}
    lead = args.lead or previous.get("chair", "codex")
    if args.mode is None and previous.get("mode") == "full":
        raise ValueError("该对话上轮使用完全访问。请指定 --full-access、--edit 或 --discuss。")
    mode = args.mode or previous.get("mode", "discuss")
    if previous and args.folder and Path(args.folder[0]).expanduser().resolve() != Path(previous["folder"]):
        raise ValueError("续聊时不能更换工作目录。")
    participants = None
    if args.participants:
        participants = list(NAMES) if args.participants == "both" else [args.participants]
        if not previous and args.lead and args.lead not in participants:
            raise ValueError("新任务的主持人必须在所选参与者中。")
    d = make_job(body, lead, mode, files=args.file, uid=args.continue_id, folders=args.folder,
                 participants=participants, share_history=args.share_history, schedule=args.schedule, executor=args.executor)
    agent = Discussion(d)
    print("AgentDuo", d["id"], file=sys.stderr, flush=True)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: agent.stop.set())
    agent.run()
    print(manuscript(d))
    print("完整记录", directory(d["id"]) / "conversation.md")
    if d["status"] not in ("done", "attention"):
        sys.exit(1)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        cli()
    except (OSError, ValueError, KeyError) as error:
        sys.exit(str(error))
