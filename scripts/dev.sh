#!/usr/bin/env bash
set -euo pipefail

export UV_CACHE_DIR="${UV_CACHE_DIR:-${TMPDIR:-/tmp}/art-of-war-uv-cache}"
export npm_config_cache="${npm_config_cache:-${TMPDIR:-/tmp}/art-of-war-npm-cache}"

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
(cd "$root/backend" && exec uv run --no-sync uvicorn app.main:app --host 127.0.0.1 --port 8000) &
backend_pid=$!
trap 'kill "$backend_pid" 2>/dev/null || true' EXIT
npm --prefix "$root/frontend" run dev -- --host "${WEB_HOST:-127.0.0.1}"
