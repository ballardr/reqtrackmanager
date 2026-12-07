#!/usr/bin/env bash
# Takes the documentation screenshots (docs/website/static/img/screenshots/) from a throwaway stack seeded with the
# demonstration data, so the images show the same, pristine data every time and never touch the development stack.
#
#   scripts/docs-screenshots.sh                       build, start, seed, take every image, remove the stack
#   scripts/docs-screenshots.sh --only a,b            take only the images named (file names without .png)
#   scripts/docs-screenshots.sh --keep                leave the stack running (reused by the next run, which skips the seed)
#   scripts/docs-screenshots.sh --out <dir>           write the images to <dir> instead of the docs folder
#   scripts/docs-screenshots.sh --list                list the images in the folder that have no entry in the manifest
#   scripts/docs-screenshots.sh --down                remove the stack and its volumes
#
# Needs Docker and the Playwright dependencies (`npm ci` in tests/playwright). The entries are in
# tests/playwright/docs-screenshots/manifest.ts; docs/development.md, "Documentation screenshots", explains how to add one.
# The stack is the Compose project `docs-shots`: frontend on http://localhost:13000, backend on http://localhost:18000.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
compose=(docker compose -p docs-shots -f "$root/tests/container/docker-compose.yml" -f "$root/tests/playwright/docs-screenshots/docker-compose.override.yml")
only=""; keep=0; list=0; out=""

while [ $# -gt 0 ]; do
  case "$1" in
    --only) only="$2"; shift 2 ;;
    --keep) keep=1; shift ;;
    --list) list=1; shift ;;
    --out) out="$2"; shift 2 ;;
    --down) "${compose[@]}" down -v --rmi local; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

export DOCS_SHOTS_BASE_URL="http://localhost:13000" DOCS_SHOTS_API_URL="http://localhost:18000"
[ -n "$out" ] && export DOCS_SHOTS_OUT="$out"

if [ "$list" = 1 ]; then
  cd "$root/tests/playwright"
  DOCS_SHOTS_LIST=1 npx playwright test -c docs-screenshots/playwright.config.ts
  exit 0
fi

"${compose[@]}" up -d --build backend frontend
until curl -fs "$DOCS_SHOTS_API_URL/health" >/dev/null; do sleep 3; done
if ! curl -fs -X POST "$DOCS_SHOTS_API_URL/api/v1/auth/login" -H 'content-type: application/json' \
     -d '{"email":"demo.admin@example.com","password":"DemoDemo123!"}' >/dev/null; then
  # Every object is created through the API; only what the images show is seeded.
  "${compose[@]}" exec -T -e DEMO_API_BASE=http://127.0.0.1:8000/api/v1 backend python scripts/seed_demo_data.py --for-testing
fi

status=0
(cd "$root/tests/playwright" && DOCS_SHOTS_ONLY="$only" npx playwright test -c docs-screenshots/playwright.config.ts) || status=$?
[ "$keep" = 1 ] || "${compose[@]}" down -v --rmi local
exit $status
