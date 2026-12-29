#!/bin/zsh
set -eu
cd "${0:A:h}/.."
echo "请解锁已配对的 iPhone，使用 USB 或保持与 Mac 在同一 Wi-Fi。"
/usr/bin/python3 -B scripts/install_iphone.py --install-only
echo "AgentDuo 已安装，请在 iPhone 上打开并选择 Mac。"
