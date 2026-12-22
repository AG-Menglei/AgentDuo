#!/bin/zsh
cd "$(dirname "$0")" || exit 1
for cli in ./agy "$HOME/.local/bin/agy" /opt/homebrew/bin/agy /usr/local/bin/agy; do
  if [[ -x "$cli" ]]; then exec "$cli" login; fi
done
exec agy login
