#!/usr/bin/env bash
# Upgrade Flipr: save a copy of the database, pull the latest code from GitHub, then rebuild and restart the Docker container.
# Usage: ./upgrade.sh
# Your data (./data) is a bind mount, so it is never touched by a rebuild. A new version can change the database, hence the copy.
set -euo pipefail

KEEP=5            # how many database copies to keep in data/upgrade-backups
WAIT=90           # seconds the new version gets to start

# Everything is in a function: bash then reads the whole script before "git pull" can replace it.
main() {
  # Always run from the folder this script lives in (where docker-compose.yml is).
  cd "$(dirname "$0")"

  # Refuse to pull over local edits to tracked files - the pull could conflict.
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    echo "Local changes found. Commit or stash them first:" >&2
    git status --short --untracked-files=no >&2
    exit 1
  fi

  local old new copy="" health="" started
  old=$(git rev-parse --short HEAD)

  if [ -n "$(docker compose ps --status running -q flipr)" ]; then
    echo "==> Saving a copy of the database..."
    # SQLite's own backup: a complete copy, also while Flipr is in use. Photos are not copied: an upgrade does not change them.
    copy=$(docker compose exec -T flipr python - "$KEEP" <<'PY'
import os, sqlite3, sys, time
data = os.environ.get("DATA_DIR", "/data")
folder = os.path.join(data, "upgrade-backups")
os.makedirs(folder, exist_ok=True)
name = f"before-{open('VERSION').read().strip()}-upgrade-{time.strftime('%Y%m%d-%H%M%S')}.db"
src, dst = sqlite3.connect(os.path.join(data, "inventory.db")), sqlite3.connect(os.path.join(folder, name))
src.backup(dst)
ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
dst.close(); src.close()
if ok != "ok":
    sys.exit("the copy is damaged: " + ok)
copies = sorted((f for f in os.listdir(folder) if f.endswith(".db")), key=lambda f: os.path.getmtime(os.path.join(folder, f)))
for f in copies[:-int(sys.argv[1])]:
    os.remove(os.path.join(folder, f))
print("data/upgrade-backups/" + name)
PY
)
    echo "Saved $copy"
  elif [ -f data/inventory.db ] && [ "${NO_BACKUP:-}" != 1 ]; then
    echo "Flipr is not running, so its database can't be copied. Start it first (docker compose up -d)," >&2
    echo "or copy the data folder yourself and run: NO_BACKUP=1 ./upgrade.sh" >&2
    exit 1
  fi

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

  echo "==> Waiting until it answers..."
  started=$SECONDS
  while [ $((SECONDS - started)) -lt "$WAIT" ]; do
    if docker compose exec -T flipr python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=4)" >/dev/null 2>&1; then
      health=ok
      break
    fi
    sleep 2
  done
  if [ "$health" != ok ]; then
    docker compose ps >&2
    docker compose logs --tail 40 flipr >&2
    echo "NOT done: Flipr $(cat VERSION) ($new) does not answer. The log is above." >&2
    [ -z "$copy" ] || echo "The code before this was $old, the database before this is $copy." >&2
    exit 1
  fi

  echo "==> Removing old unused images..."
  docker image prune -f >/dev/null

  echo "==> Status:"
  docker compose ps
  echo "Done. Flipr $(docker compose exec -T flipr cat VERSION | tr -d '\r\n') ($new) is running."
}

main "$@"
exit
