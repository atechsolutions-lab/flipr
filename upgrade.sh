#!/usr/bin/env bash
# Upgrade Flipr: pull the latest code from GitHub, then rebuild and restart the Docker container.
# Usage: ./upgrade.sh
# Your data (./data) is a bind mount, so it is never touched by a rebuild.
set -euo pipefail

# Always run from the folder this script lives in (where docker-compose.yml is).
cd "$(dirname "$0")"

# Refuse to pull over local edits to tracked files - the pull could conflict.
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "Local changes found. Commit or stash them first:" >&2
  git status --short --untracked-files=no >&2
  exit 1
fi

old=$(git rev-parse --short HEAD)

echo "==> Pulling latest from GitHub..."
git pull --ff-only

new=$(git rev-parse --short HEAD)
if [ "$old" = "$new" ]; then
  echo "Already at $new. Rebuilding anyway (picks up base image / dependency changes)."
else
  echo "Updated $old -> $new"
  git --no-pager log --oneline "$old..$new"
fi

echo "==> Rebuilding and restarting container..."
docker compose up -d --build

echo "==> Removing old unused images..."
docker image prune -f >/dev/null

echo "==> Status:"
docker compose ps
echo "Done. Flipr $(cat VERSION) ($new)."
