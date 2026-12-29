"""Sign AgentDuo locally and install it on one paired iPhone via Xcode (USB or Wi-Fi)."""
import argparse
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from remote import network

BUILD = ROOT / "dist" / "ios"
APP = BUILD / "Build" / "Products" / "Debug-iphoneos" / "AgentDuo.app"
PROFILE = APP / "embedded.mobileprovision"


def profile():
    data = subprocess.check_output(["security", "cms", "-D", "-i", PROFILE], stderr=subprocess.DEVNULL)
    return plistlib.loads(data)


def device_seeds(topology):
    _, host, name, _, peers = topology
    devices = {host: name}
    for peer in peers:
        address = urlsplit(peer["url"])
        if (address.scheme == "https" and address.port == 47631 and address.hostname
                and address.hostname.partition(".")[2] == host.partition(".")[2]):
            devices.setdefault(address.hostname, peer["name"])
    rows = [{"host": h, "name": n} for h, n in devices.items()]
    return host, base64.b64encode(json.dumps(rows, ensure_ascii=False).encode()).decode()


def select_iphone(entries, provisioned):
    phones = [x for x in entries if x["hardwareProperties"].get("deviceType") == "iPhone"
              and x["connectionProperties"].get("pairingState") == "paired"]
    # If the plugged-in phone isn't provisioned, never silently update a wireless one.
    wired = [x for x in phones if x["connectionProperties"].get("transportType") == "wired"]
    candidates = [x for x in (wired or phones) if x["hardwareProperties"].get("udid") in provisioned]
    if len(candidates) != 1:
        raise ValueError("请通过 USB 连接一部已配对且包含在签名中的 iPhone。")
    return candidates[0]


def paired_iphone(provisioned):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "devices.json"
        subprocess.run(["xcrun", "devicectl", "list", "devices", "--timeout", "15",
                        "--json-output", path], check=True, stdout=subprocess.DEVNULL)
        return select_iphone(json.loads(path.read_bytes())["result"]["devices"], provisioned)


def build(team):
    host, devices = device_seeds(network())
    subprocess.run(["xcodebuild", "-quiet", "-project", ROOT / "ios" / "AgentDuo.xcodeproj",
                    "-scheme", "AgentDuo", "-configuration", "Debug", "-destination", "generic/platform=iOS",
                    "-derivedDataPath", BUILD, "-allowProvisioningUpdates", f"DEVELOPMENT_TEAM={team}",
                    f"AGENTDUO_HOST={host}", f"AGENTDUO_DEVICES={devices}", "build"], check=True)
    info = plistlib.loads((APP / "Info.plist").read_bytes())
    if info.get("AgentDuoHost") != host or info.get("AgentDuoDevices") != devices:
        raise ValueError("构建中的设备列表与本机 Tailscale 设备不符。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--team", help="Apple development team ID, defaults to the last local build")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--build-only", action="store_true", help="sign and verify without a connected phone")
    group.add_argument("--install-only", action="store_true", help="install the previously signed local build")
    args = parser.parse_args()
    xcode = Path("/Applications/Xcode.app/Contents/Developer")
    if xcode.is_dir():
        os.environ.setdefault("DEVELOPER_DIR", str(xcode))
    if args.install_only and not PROFILE.is_file():
        raise ValueError("没有已签名的安装包，请先按使用说明构建 iPhone 版。")
    team = args.team or (profile()["TeamIdentifier"][0] if PROFILE.is_file() else "")
    if not re.fullmatch("[A-Z0-9]{10}", team):
        raise ValueError("首次构建请用 --team 指定 Xcode 开发团队 ID。")
    if not args.install_only:
        build(team)
    subprocess.run(["codesign", "--verify", "--strict", APP], check=True)
    info = plistlib.loads((APP / "Info.plist").read_bytes())
    signing = profile()
    bundle = "app.agentduo.mobile." + team.lower()
    if (info["CFBundleIdentifier"] != bundle or team not in signing["TeamIdentifier"]
            or signing["Entitlements"].get("application-identifier") != team + "." + bundle):
        raise ValueError("请检查 App 的包名和签名团队。")
    expiry = signing["ExpirationDate"].replace(tzinfo=timezone.utc).astimezone()
    if expiry <= datetime.now(timezone.utc):
        raise ValueError("签名已过期，请去掉 --install-only 重新构建。")
    print("AgentDuo", info["CFBundleShortVersionString"], "签名有效期至", expiry.strftime("%Y-%m-%d %H:%M %Z"), flush=True)
    if args.build_only:
        return
    phone = paired_iphone(signing.get("ProvisionedDevices", []))
    result = subprocess.run(["xcrun", "devicectl", "device", "install", "app", "--device",
                             phone["identifier"], "--timeout", "60", APP])
    if result.returncode:
        raise ValueError("Xcode 未能完成安装。请将已配对的 iPhone 解锁，连接同一 Wi-Fi 或 USB 后重试。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
