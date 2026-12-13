#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
(cd "$root/backend" && uv run --no-sync pytest -q)
npm --prefix "$root/frontend" run build
if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then
  (cd "$root" && docker compose --profile ollama config --quiet)
else
  echo 'Docker Compose не найден; проверка Compose пропущена.'
fi
