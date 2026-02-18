#!/usr/bin/env sh
# Run backend + frontend locally. From repo root: ./scripts/dev.sh
# Same as: npm run dev:all
cd "$(dirname "$0")/.."
exec npm run dev:all
