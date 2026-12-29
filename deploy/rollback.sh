#!/usr/bin/env bash
# Restores a backup: rollback.sh [archive]. Uses the newest one if none is named.
# Code and settings are restored. Recorded data is kept unless --with-data is given.
set -Eeuo pipefail
LIVE=/opt/hfprop; DATA=0; FILE=""
for a in "$@"; do [[ "$a" == --with-data ]] && DATA=1 || FILE="$a"; done
[[ $EUID -eq 0 ]] || { echo "Run this with sudo." >&2; exit 1; }
FILE="${FILE:-$(ls -1t /var/backups/hfprop/hfprop-*.tar.gz 2>/dev/null | head -1)}"
[[ -f "$FILE" ]] || { echo "No backup found." >&2; exit 1; }
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
tar -C "$TMP" -xzf "$FILE"
[[ -f "$TMP/app/main.py" ]] || { echo "$FILE is not an HFProp backup." >&2; exit 1; }
systemctl stop hfprop.service 2>/dev/null || true
rm -rf "$LIVE/app" "$LIVE/deploy"
cp -r "$TMP/app" "$TMP/deploy" "$TMP/requirements.txt" "$LIVE/"
chown -R root:root "$LIVE/app" "$LIVE/deploy"; chmod -R a+rX "$LIVE/app" "$LIVE/deploy"
install -o root -g hfprop -m 0640 "$TMP/.env" "$LIVE/.env"
if [[ $DATA -eq 1 && -f "$TMP/data/hfprop.sqlite3" ]]; then
  rm -f "$LIVE"/data/hfprop.sqlite3*
  install -o hfprop -g hfprop -m 0640 "$TMP/data/hfprop.sqlite3" "$LIVE/data/hfprop.sqlite3"
fi
"$LIVE/.venv/bin/python" -m pip install -q --disable-pip-version-check -r "$LIVE/requirements.txt"
install -m 0644 "$LIVE/deploy/hfprop.service" /etc/systemd/system/hfprop.service
systemctl daemon-reload
systemctl start hfprop.service
bash "$LIVE/deploy/healthcheck.sh"
echo "Restored $FILE"
