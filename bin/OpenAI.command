#!/bin/zsh
for cli in "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex" "/Applications/Codex.app/Contents/Resources/codex" "$HOME/.local/bin/codex" "/opt/homebrew/bin/codex" "/usr/local/bin/codex"; do
  if [[ -x "$cli" ]]; then exec "$cli" login; fi
done
exec codex login
