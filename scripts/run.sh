#!/usr/bin/env bash
# Single-command launcher for Chassis (macOS / Linux)
# Installs or rebuilds local repo dependencies only when missing or outdated, then starts Chassis.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$REPO_ROOT/apps/backend"
FRONTEND_DIR="$REPO_ROOT/apps/frontend"

REBUILD=0
NO_OPEN=0
CHASSIS_ARGS=()
for arg in "$@"; do
  if [ "$arg" = "--rebuild" ]; then
    REBUILD=1
  elif [ "$arg" = "--no-open" ]; then
    NO_OPEN=1
  else
    CHASSIS_ARGS+=("$arg")
  fi
done

if ! command -v uv >/dev/null 2>&1; then
  echo "Error: uv is required. Install it from https://docs.astral.sh/uv/getting-started/installation/" >&2
  exit 1
fi

VENV_DIR="$BACKEND_DIR/.venv"
SYNC_STAMP="$VENV_DIR/.chassis-sync.stamp"
NEEDS_BACKEND_SYNC=$REBUILD
if [ ! -d "$VENV_DIR" ] || [ ! -f "$SYNC_STAMP" ]; then
  NEEDS_BACKEND_SYNC=1
elif [ "$BACKEND_DIR/pyproject.toml" -nt "$SYNC_STAMP" ]; then
  NEEDS_BACKEND_SYNC=1
fi

if [ "$NEEDS_BACKEND_SYNC" -eq 1 ]; then
  echo "Syncing backend dependencies..."
  (cd "$BACKEND_DIR" && uv sync --inexact)
  touch "$SYNC_STAMP"
fi

NODE_MODULES="$FRONTEND_DIR/node_modules"
NEEDS_FRONTEND_INSTALL=$REBUILD
if [ ! -d "$NODE_MODULES" ]; then
  NEEDS_FRONTEND_INSTALL=1
elif [ -f "$FRONTEND_DIR/package-lock.json" ] && [ -f "$NODE_MODULES/.package-lock.json" ] && [ "$FRONTEND_DIR/package-lock.json" -nt "$NODE_MODULES/.package-lock.json" ]; then
  NEEDS_FRONTEND_INSTALL=1
fi

DIST_INDEX="$FRONTEND_DIR/dist/index.html"
NEEDS_FRONTEND_BUILD=$REBUILD
if [ "$NEEDS_FRONTEND_INSTALL" -eq 1 ] || [ ! -f "$DIST_INDEX" ]; then
  NEEDS_FRONTEND_BUILD=1
elif [ -n "$(find "$FRONTEND_DIR/src" "$FRONTEND_DIR/public" "$FRONTEND_DIR/index.html" "$FRONTEND_DIR/package.json" -newer "$DIST_INDEX" 2>/dev/null | head -n 1)" ]; then
  NEEDS_FRONTEND_BUILD=1
fi

if [ "$NEEDS_FRONTEND_INSTALL" -eq 1 ] || [ "$NEEDS_FRONTEND_BUILD" -eq 1 ]; then
  if ! command -v npm >/dev/null 2>&1; then
    echo "Error: Node.js and npm are required to build the frontend dashboard." >&2
    exit 1
  fi
  if [ "$NEEDS_FRONTEND_INSTALL" -eq 1 ]; then
    echo "Installing frontend dependencies..."
    (cd "$FRONTEND_DIR" && npm install --no-audit --no-fund)
  fi
  if [ "$NEEDS_FRONTEND_BUILD" -eq 1 ]; then
    echo "Building frontend dashboard..."
    (cd "$FRONTEND_DIR" && npm run build)
  fi
fi

ROOT_ARGS=()
REST_ARGS=()
i=0
while [ "$i" -lt "${#CHASSIS_ARGS[@]}" ]; do
  arg="${CHASSIS_ARGS[$i]}"
  if [ "$arg" = "--config" ] && [ $((i + 1)) -lt "${#CHASSIS_ARGS[@]}" ]; then
    ROOT_ARGS+=("$arg" "${CHASSIS_ARGS[$((i + 1))]}")
    i=$((i + 2))
    continue
  fi
  if [[ "$arg" == --config=* ]]; then
    ROOT_ARGS+=("$arg")
    i=$((i + 1))
    continue
  fi
  REST_ARGS+=("$arg")
  i=$((i + 1))
done

HAS_OTHER_SUBCOMMAND=0
HAS_START=0
HAS_OPEN=0
for arg in "${REST_ARGS[@]+"${REST_ARGS[@]}"}"; do
  case "$arg" in
    stop|status|version|-h|--help) HAS_OTHER_SUBCOMMAND=1 ;;
    start) HAS_START=1 ;;
    --open) HAS_OPEN=1 ;;
  esac
done

FINAL_ARGS=("${ROOT_ARGS[@]+"${ROOT_ARGS[@]}"}")
if [ "$HAS_OTHER_SUBCOMMAND" -eq 1 ]; then
  FINAL_ARGS+=("${REST_ARGS[@]+"${REST_ARGS[@]}"}")
elif [ "$HAS_START" -eq 1 ]; then
  FINAL_ARGS+=("${REST_ARGS[@]+"${REST_ARGS[@]}"}")
  if [ "$NO_OPEN" -eq 0 ] && [ "$HAS_OPEN" -eq 0 ]; then
    FINAL_ARGS+=("--open")
  fi
else
  FINAL_ARGS+=("start")
  if [ "$NO_OPEN" -eq 0 ] && [ "$HAS_OPEN" -eq 0 ]; then
    FINAL_ARGS+=("--open")
  fi
  FINAL_ARGS+=("${REST_ARGS[@]+"${REST_ARGS[@]}"}")
fi

exec uv run --no-sync --directory "$BACKEND_DIR" chassis "${FINAL_ARGS[@]+"${FINAL_ARGS[@]}"}"
