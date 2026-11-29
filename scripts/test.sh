#!/usr/bin/env bash
# Runs the tests against Home Assistant 2026.10.4 (venv in WSL: ~/ha-test/.venv).
# From Windows:  wsl.exe -d Ubuntu -- bash scripts/test.sh   (im Repo-Ordner)
# Extra arguments go to pytest, e.g. -k number
set -e
cd "$(dirname "$0")/.."
exec ~/ha-test/.venv/bin/python -m pytest -v --color=yes -p no:cacheprovider -p no:logging "$@"
