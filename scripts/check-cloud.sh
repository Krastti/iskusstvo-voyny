#!/usr/bin/env bash
set -euo pipefail

export UV_CACHE_DIR="${UV_CACHE_DIR:-${TMPDIR:-/tmp}/art-of-war-uv-cache}"
export npm_config_cache="${npm_config_cache:-${TMPDIR:-/tmp}/art-of-war-npm-cache}"

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
(cd "$root/backend" && uv run --no-sync pytest -q)
npm --prefix "$root/frontend" run build
node --experimental-strip-types --test "$root/frontend/tests/audio.test.mjs"
if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then
  (cd "$root" && docker compose config --quiet)
else
  echo 'Docker Compose не найден; проверка Compose пропущена.'
fi
