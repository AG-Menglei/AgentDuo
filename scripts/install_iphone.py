"""Build and install a development copy for one paired USB iPhone."""
import argparse
from datetime import timezone
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from remote import network

BUILD = ROOT / "dist" / "ios"
APP = BUILD / "Build" / "Products" / "Debug-iphoneos" / "AgentDuo.app"
PROFILE = APP / "embedded.mobileprovision"


def profile():
    data = subprocess.check_output(["security", "cms", "-D", "-i", PROFILE], stderr=subprocess.DEVNULL)
    return plistlib.loads(data)


def usb_iphone():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "devices.json"
        subprocess.run(["xcrun", "devicectl", "list", "devices", "--timeout", "15",
                        "--json-output", path], check=True, stdout=subprocess.DEVNULL)
        phones = []
        for entry in json.loads(path.read_bytes())["result"]["devices"]:
            connection = entry["connectionProperties"]
            if (entry["hardwareProperties"].get("deviceType") == "iPhone"
                    and connection.get("transportType") == "wired" and connection.get("pairingState") == "paired"):
                phones.append(entry)
        if len(phones) != 1:
            raise ValueError("请通过数据线仅连接一部与此 Mac 配对的 iPhone。")
        return phones[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--team", help="Apple development team ID, defaults to the last local build")
    parser.add_argument("--build-only", action="store_true", help="sign and verify without installing")
    args = parser.parse_args()
    xcode = Path("/Applications/Xcode.app/Contents/Developer")
    if xcode.is_dir():
        os.environ.setdefault("DEVELOPER_DIR", str(xcode))
    team = args.team or (profile()["TeamIdentifier"][0] if PROFILE.is_file() else "")
    if not re.fullmatch("[A-Z0-9]{10}", team):
        raise ValueError("首次构建请用 --team 指定 Xcode 开发团队 ID。")
    phone = usb_iphone()
    host = network()[1]
    subprocess.run(["xcodebuild", "-quiet", "-project", ROOT / "ios" / "AgentDuo.xcodeproj",
                    "-scheme", "AgentDuo", "-configuration", "Debug", "-destination", "generic/platform=iOS",
                    "-derivedDataPath", BUILD, "-allowProvisioningUpdates", f"DEVELOPMENT_TEAM={team}",
                    f"AGENTDUO_HOST={host}", "build"], check=True)
    subprocess.run(["codesign", "--verify", "--strict", APP], check=True)
    info = plistlib.loads((APP / "Info.plist").read_bytes())
    signing = profile()
    if (info.get("AgentDuoHost") != host or info["CFBundleIdentifier"] != "app.agentduo.mobile." + team.lower()
            or team not in signing["TeamIdentifier"]):
        raise ValueError("请检查 App 的 Mac 域名和签名团队。")
    if phone["hardwareProperties"]["udid"] not in signing.get("ProvisionedDevices", []):
        raise ValueError("签名不包含这部 iPhone，请先在 Xcode 中为此设备配置开发签名。")
    expiry = signing["ExpirationDate"].replace(tzinfo=timezone.utc).astimezone()
    print("签名有效期至", expiry.strftime("%Y-%m-%d %H:%M %Z"), flush=True)
    if not args.build_only:
        subprocess.run(["xcrun", "devicectl", "device", "install", "app", "--device",
                        phone["identifier"], "--timeout", "90", APP], check=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
