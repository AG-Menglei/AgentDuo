"""Build a local, ad-hoc signed AgentDuo disk image. No upload or credentials."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from room import SAMPLE, manuscript


def example(resources):
    # The demo is generated from static text. Never copy saved tasks, IDs or logs.
    request = "为能统计字数、去除空行的文本工具取一个四字以内的名字，并说明理由。"
    rows = [
        ("codex", "独立提案", request, "我建议叫「字简」，突出文字精简。"),
        ("agy", "独立提案", request, "我建议叫「净行计字」，直接点明两个功能。"),
        ("codex", "交叉质疑", "评估「净行计字」。", "「净行」可能让人以为会删掉所有行。能否改用「净文」？"),
        ("agy", "交叉质疑", "评估「字简」。", "「字简」很简洁，但用户能看出它能统计字数吗？"),
        ("codex", "回应质疑", "回应字数统计难以辨认的问题。", "保留「计字」，改为「净文计字」。"),
        ("agy", "回应质疑", "回应「净行」的歧义。", "我接受「净文」，建议保留「计字」。"),
        ("codex", "综合交付", "综合双方意见。", "**净文计字**\n\n「净文」表示清理空行，「计字」说明能统计字数。"),
        ("agy", "独立验收", "复核命名及理由。", "PASS\n\n共四个字，理由覆盖两个功能。"),
    ]
    stamp = 1704160800
    messages = [dict(who="user", stage="任务", text=request, time=stamp)]
    exchanges = []
    for i, (who, stage, prompt, answer) in enumerate(rows, 1):
        meta = dict(who=who, stage=stage, time=stamp+i*10)
        messages.append(dict(**meta, text=answer))
        exchanges.append(dict(**meta, prompt=prompt, response=answer))
    data = dict(id=SAMPLE, title="协作示例 · 为文本工具命名", folder="示例工作目录",
                mode="discuss", chair="codex", sessions={}, cursor={}, participants=["codex","agy"],
                messages=messages, exchanges=exchanges, status="done", detail="模拟示例",
                created=stamp, updated=messages[-1]["time"])
    folder = resources / "examples" / SAMPLE
    folder.mkdir(parents=True)
    (folder / "state.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    (folder / "conversation.md").write_text(manuscript(data), encoding="utf-8")


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def build_app(stage, arch):
    app = stage / "AgentDuo.app"
    contents = app / "Contents"
    resources = contents / "Resources"
    binary = contents / "MacOS/AgentDuo"
    binary.parent.mkdir(parents=True)
    resources.mkdir()
    shutil.copyfile(ROOT / "src/Info.plist", contents / "Info.plist")
    shutil.copyfile(ROOT / "ui/AgentDuo.icns", resources / "AgentDuo.icns")
    # Explicit allowlist: exclude bin/agy, local configuration, caches and workspace data.
    for filename in (
        "src/agents.py", "src/duo.py", "src/evidence.py", "src/exchange.py", "src/room.py", "src/live.py",
        "src/activity.py", "src/remote.py",
        "bin/Google.command", "bin/OpenAI.command",
        "ui/index.html", "ui/app.js", "ui/roles.js", "ui/roles.css", "ui/markdown.js", "ui/markdown.css", "ui/style.css",
        "ui/mobile/index.html", "ui/mobile/mobile.js", "ui/mobile/mobile.css",
        "ui/mobile/icon.png", "ui/mobile/manifest.webmanifest",
        "ui/vendor/highlight.min.js", "ui/vendor/highlight.LICENSE",
        "ui/vendor/markdown-it.min.js", "ui/vendor/markdown-it.LICENSE",
    ):
        dest = resources / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / filename, dest)
        if dest.suffix == ".command":
            dest.chmod(0o755)
    example(resources)
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    target = arch + "-apple-macosx" + info["LSMinimumSystemVersion"]
    sdk = subprocess.check_output(["xcrun", "--sdk", "macosx", "--show-sdk-path"], text=True).strip()
    cache = os.environ.get("SWIFT_MODULECACHE_PATH")
    flags = ["-module-cache-path", cache] if cache else []
    run("xcrun", "swiftc", *flags, "-target", target, "-sdk", sdk, "-O", "-D", "PACKAGED",
        "-file-prefix-map", str(ROOT) + "=.", "src/main.swift", "-framework", "AppKit",
        "-framework", "WebKit", "-o", binary)
    run("xcrun", "lipo", binary, "-verify_arch", arch)
    run("codesign", "--force", "--sign", "-", "--timestamp=none", app)
    run("codesign", "--verify", "--strict", app)
    return info["CFBundleShortVersionString"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arch", choices=("arm64", "x86_64"), default="arm64")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    options = parser.parse_args()
    out = options.output.resolve()
    out.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="agentduo-dmg-", dir=out) as work:
        stage = Path(work) / "volume"
        version = build_app(stage, options.arch)
        (stage / "Applications").symlink_to("/Applications")
        shutil.copyfile(ROOT / "scripts/安装说明.txt", stage / "安装说明.txt")
        name = f"AgentDuo-{version}-macOS-{options.arch}-test.dmg"
        image = Path(work) / name
        run("hdiutil", "create", "-srcfolder", stage, "-volname", "AgentDuo",
            "-fs", "HFS+", "-format", "UDZO", image)
        run("hdiutil", "verify", image)
        digest = hashlib.sha256(image.read_bytes()).hexdigest()
        image.replace(out / name)
        (out / (name + ".sha256")).write_text(f"{digest}  {name}\n", encoding="utf-8")
        print(out / name)


if __name__ == "__main__":
    main()
