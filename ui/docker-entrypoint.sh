#!/usr/bin/env bash
# Astro web-tier entrypoint. ui/ is bind-mounted at /app, so node_modules lives
# on the host for IDE completion; install it on first run.
set -e

cd /app

if [ ! -e node_modules/.package-lock.json ]; then
  echo "[ui] node_modules missing — installing dependencies (first run can take a few minutes)..."
  npm install
fi

# Remove any stale Astro dev-server lock. Astro records the server PID in
# .astro/dev.json and refuses to start if that PID looks alive — but in a
# container a leftover lock from a killed container falsely reads as running.
rm -f /app/.astro/dev.json

exec "$@"
