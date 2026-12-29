#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "== server tests =="
PYTHONPATH=server python3 -m pytest -q server/tests

if [ ! -d web/node_modules ]; then
  echo "web/node_modules missing; run: npm --prefix web install" >&2
  exit 1
fi

echo "== web typecheck =="
npm --prefix web run typecheck

echo "== blink firmware check =="
npm --prefix web run check:blink

echo "== web build =="
npm --prefix web run build

if [ -f scripts/check_local_only.py ]; then
  echo "== local-only bundle check =="
  python3 scripts/check_local_only.py
fi
