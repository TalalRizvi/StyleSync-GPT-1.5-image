#!/usr/bin/env sh
# Check that Node and npm are available. Print setup instructions if not.

set -e

if command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1; then
  echo "Node:  $(node -v)"
  echo "npm:   $(npm -v)"
  echo ""
  echo "Environment OK. From repo root run: npm install && npm run dev"
  exit 0
fi

echo "Node.js / npm not found."
echo ""
echo "This project needs Node.js (which includes npm). Install it first:"
echo ""
echo "  macOS (Homebrew):  brew install node"
echo "  Or install nvm, then run: nvm install && nvm use"
echo "  Or download from:  https://nodejs.org"
echo ""
echo "See README.md for full setup steps."
exit 1
