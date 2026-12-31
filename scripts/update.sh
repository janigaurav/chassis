#!/usr/bin/env bash
# Safe update script for Chassis (macOS / Linux)
# Backs up local config and database, pulls latest commits, rebuilds frontend, and syncs backend.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

if [ ! -d ".git" ]; then
  echo "Error: this folder is not a Git checkout. Cannot auto-update." >&2
  exit 1
fi

if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "Error: tracked files have uncommitted changes. Commit or stash them before updating." >&2
  exit 1
fi

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_DIR="$REPO_ROOT/data/backups/update-$STAMP"
mkdir -p "$BACKUP_DIR"

for rel in "data/chassis.db" "data/.local_api_key" "config/local.yaml"; do
  if [ -f "$REPO_ROOT/$rel" ]; then
    cp -p "$REPO_ROOT/$rel" "$BACKUP_DIR/$(basename "$rel")"
  fi
done
echo "Backup saved to $BACKUP_DIR"

BRANCH="$(git rev-parse --abbrev-ref HEAD)"
if [ "$BRANCH" = "HEAD" ]; then
  echo "Error: detached HEAD detected. Switch to a branch (e.g. main) before updating." >&2
  exit 1
fi

echo "Pulling latest commits from origin/$BRANCH..."
git pull --ff-only origin "$BRANCH"

restore_if_missing() {
  local name="$1"
  local rel="$2"
  if [ -f "$BACKUP_DIR/$name" ] && [ ! -f "$REPO_ROOT/$rel" ]; then
    mkdir -p "$(dirname "$REPO_ROOT/$rel")"
    cp -p "$BACKUP_DIR/$name" "$REPO_ROOT/$rel"
    echo "Restored $rel from backup."
  fi
}
restore_if_missing "chassis.db" "data/chassis.db"
restore_if_missing ".local_api_key" "data/.local_api_key"
restore_if_missing "local.yaml" "config/local.yaml"

echo "Syncing backend dependencies..."
(cd "$REPO_ROOT/apps/backend" && uv sync)

echo "Rebuilding frontend dashboard..."
(cd "$REPO_ROOT/apps/frontend" && npm install --no-audit --no-fund && npm run build)

echo "Update complete. Start Chassis with: uv run --directory apps/backend chassis"
