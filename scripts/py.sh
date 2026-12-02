#!/usr/bin/env bash
# WSL에서 윈도우 파이썬(.venv 우선)을 부른다.
cd "$(dirname "$0")/.." || exit 1
if [ -x .venv/Scripts/python.exe ]; then
  exec .venv/Scripts/python.exe "$@"
fi
exec python.exe "$@"
