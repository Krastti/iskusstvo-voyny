#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export UV_CACHE_DIR="${UV_CACHE_DIR:-${TMPDIR:-/tmp}/art-of-war-uv-cache}"
export npm_config_cache="${npm_config_cache:-${TMPDIR:-/tmp}/art-of-war-npm-cache}"
for command in uv node npm; do
  command -v "$command" >/dev/null || { echo "Не установлен $command" >&2; exit 1; }
done
node -e 'const [major, minor] = process.versions.node.split(".").map(Number); if (major !== 24 && !(major === 22 && minor >= 12)) { console.error("Нужен Node 24.x или Node 22.12+"); process.exit(1); }'
(cd "$root/backend" && uv sync --locked --python 3.13)
npm --prefix "$root/frontend" ci --ignore-scripts --no-audit --no-fund
