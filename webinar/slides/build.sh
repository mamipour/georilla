#!/usr/bin/env bash
# Rebuilds flow.bundle.js, the script flow.html loads. Run it after changing anything in src/.
set -euo pipefail
cd "$(dirname "$0")"
../../frontend/node_modules/.bin/esbuild src/flow.js --bundle --format=iife --minify --target=es2020 --outfile=flow.bundle.js
