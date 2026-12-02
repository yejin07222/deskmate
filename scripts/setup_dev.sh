#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/.."
[ -x .venv/Scripts/python.exe ] || python.exe -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt -r requirements-dev.txt
