#!/bin/sh
# Usage: zod-setup.sh <zod-repo-working-copy> <harness-dir>
# One-time: <harness-dir> gets vitest installed (pnpm add vitest@4 typescript; needs the pnpm store/network once).
# Then the working copy gets a node_modules symlink to it. test_cmd.txt uses the vitest config shipped next to this script.
set -e
REPO="$1"; H="$2"
mkdir -p "$H"
if [ ! -d "$H/node_modules/vitest" ]; then
  (cd "$H" && echo '{"name":"zh","private":true,"type":"module"}' > package.json && pnpm add vitest@4 typescript)
fi
ln -sfn "$H/node_modules" "$REPO/node_modules"
cp "$(dirname "$0")/vitest.bugfix.config.mjs" "$REPO/vitest.bugfix.config.mjs"
