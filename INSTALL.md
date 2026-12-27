# Installing Flipr

Flipr is one small web app plus a data folder (a SQLite database and your photos). Pick **Docker** (easiest) or **plain Python**.

## Requirements
- Docker with the Compose plugin, **or** Python 3.12+
- About 200 MB of disk for the app, plus space for photos
- A browser on your PC or phone, on the same network as the server

## Option 1: Docker (recommended)

```bash
git clone <your-repo-url> flipr
cd flipr
docker compose up -d --build
```

Open `http://<server-ip>:8000` from any device on your network.

**Check that it is running**
```bash
docker compose ps                     # STATUS should say "healthy" after about 30 s
curl http://localhost:8000/healthz    # {"ok": true}
docker compose logs -f                # live logs (Ctrl+C to leave)
```

**Permission errors on `./data`**
The container runs as an unprivileged user (uid 1000). If that user can't write to `./data`:
```bash
sudo chown -R 1000:1000 data
# or run as your own user:
FLIPR_UID=$(id -u) FLIPR_GID=$(id -g) docker compose up -d
```

**RHEL / Fedora (SELinux):** the compose file already mounts the data folder with `:Z`, so no extra step is needed.

## Option 2: Plain Python

```bash
git clone <your-repo-url> flipr
cd flipr
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

Data is stored in `./data`. Set the `DATA_DIR` environment variable to use another folder.

HEIC photos from iPhones are converted by `pillow-heif`, which is installed from `requirements.txt` as a prebuilt package on common Linux and macOS systems.

### Keep it running (systemd example)
Sample unit, adjust the user and paths. Save as `/etc/systemd/system/flipr.service`:
```ini
[Unit]
Description=Flipr inventory
After=network.target

[Service]
User=flipr
WorkingDirectory=/opt/flipr
Environment=DATA_DIR=/opt/flipr/data
ExecStart=/opt/flipr/.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000
Restart=on-failure

[Install]
WantedBy=multi-user.target
```
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now flipr
```
This binds to `127.0.0.1` so it is only reachable through a reverse proxy (see below). Use `0.0.0.0` if you want direct LAN access.

## Settings

| Setting | Where | What it does |
|---|---|---|
| `APP_PASSWORD` | environment / `docker-compose.yml` | Require a login (HTTP basic auth, any username). Off by default. |
| `TZ` | `docker-compose.yml` | Time zone, default `America/Toronto`. |
| `MAX_UPLOAD_MB` | environment | Largest single photo accepted, default 25. |
| `MAX_RESTORE_MB` | environment | Largest backup zip Settings → Data can restore, default 2048. |
| `DATA_DIR` | environment | Where the database and photos live. |
| `ports` | `docker-compose.yml` | Change `8000:8000` to use another host port. |
| `FLIPR_UID` / `FLIPR_GID` | environment | User that owns `./data` (Docker only). |

To enable the password with Docker, uncomment `APP_PASSWORD: "change-me"` in `docker-compose.yml`, set your own value, then run `docker compose up -d`.

## HTTPS (recommended with a password or outside your LAN)

Put a reverse proxy in front. Sample Caddy config, untested, adjust names and ports:
```
flipr.lan {
    tls internal
    reverse_proxy 127.0.0.1:8000
}
```
Some browser features (one-click copy, installing to the phone home screen) need HTTPS. Flipr still works over plain http without them.

## First run

1. Open the app. Sample categories, fields and dropdown lists are created automatically.
2. **Settings → Platforms & fees:** the defaults (eBay.ca 13% + $0.30, Facebook 0%) are placeholders. Enter your real rates.
3. **Settings → Catalog (Fields / Categories):** adjust the fields for what you sell.
4. Add your first item with **+ Add item**.

On a phone, open the same address and use the browser's "Add to Home Screen" (needs HTTPS).

## Backups

Back up the **whole `data` folder**. It holds `inventory.db`, its `-wal` / `-shm` files, and `photos/`.

```bash
docker compose stop
tar czf flipr-backup-$(date +%F).tgz data
docker compose start
```

**Restore:** stop Flipr, extract the archive so `./data` contains `inventory.db` and `photos/`, then start it again.

**Easier, from the app:** *Settings → Data → Download backup* saves a zip (database + photos) while Flipr keeps running, and *Restore from backup…* loads one again. Restore replaces everything, after saving a safety copy of the current data in `data/safety/` (the newest 5 are kept). A backup made by an older Flipr is upgraded automatically; one from a newer Flipr is refused. If the reverse proxy limits upload size, raise it (nginx: `client_max_body_size`).

## Updating

```bash
git pull
docker compose up -d --build          # Docker
# plain Python: git pull, pip install -r requirements.txt, restart the service
```

Database upgrades run automatically on start. Before changing anything, Flipr copies your old database next to it as `data/inventory.db.v9.bak` (the number is the database version you upgraded from). To go back to an older Flipr, put that file back as `inventory.db` (with Flipr stopped, and without the `-wal`/`-shm` files) before you start the old version. `./upgrade.sh` also saves a copy of the database in `data/upgrade-backups/` before every upgrade. Back up first anyway.

## Uninstall

```bash
docker compose down            # stops and removes the container
rm -rf data                    # only if you want to delete all your inventory and photos
```

## Troubleshooting

| Problem | Fix |
|---|---|
| Page won't load from another device | Check the server firewall allows port 8000 and use the server's IP, not `localhost`. |
| `unable to open database file` / permission denied | Fix ownership of `./data` (see above). |
| Container shows `unhealthy` | `docker compose logs` and look for the first error. |
| Photo upload fails | Photo is larger than `MAX_UPLOAD_MB`, or the reverse proxy limits body size (nginx: raise `client_max_body_size`). |
| Every save says "Refused: this request came from a web page on another address" | The reverse proxy changes the address. Pass it on (nginx: `proxy_set_header Host $http_host;`). |
| Forgot the password | Change `APP_PASSWORD` and restart. |
