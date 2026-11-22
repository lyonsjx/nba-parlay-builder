#!/bin/zsh
set -e
cd -- "$(dirname -- "$0")/overhaul"
if [[ -x .venv/bin/python ]]; then
  exec .venv/bin/python -m courtside --serve "$@"
fi
exec python3 -m courtside --serve "$@"
