#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
contents="AgentDuo.app/Contents"
mkdir -p "$contents/MacOS" "$contents/Resources"
cp src/Info.plist "$contents/"
swiftc -O src/main.swift -o "$contents/MacOS/AgentDuo" -framework AppKit -framework WebKit
if test -f ui/AgentDuo.icns; then cp ui/AgentDuo.icns "$contents/Resources/"; fi
codesign --sign - --force --timestamp=none AgentDuo.app
