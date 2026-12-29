#!/usr/bin/env bash
# Installs or upgrades HFProp in /opt/hfprop. Does not touch ContestProp or Caddy.
# An existing install is backed up first and restored if the new version is not healthy.
set -Eeuo pipefail
umask 022
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LIVE=/opt/hfprop
[[ $EUID -eq 0 ]] || { echo "Run this with sudo." >&2; exit 1; }
[[ "$SRC" != "$LIVE" ]] || { echo "Run this from a separate checkout, not from $LIVE." >&2; exit 1; }
bash "$SRC/deploy/preflight.sh"

cp_pid(){ systemctl show -p MainPID --value contestprop.service 2>/dev/null || true; }
CP_BEFORE="$(cp_pid)"
BACKUP=""
if [[ -d "$LIVE/app" ]]; then BACKUP="$(bash "$SRC/deploy/backup.sh" | tail -1)"; echo "Backed up to $BACKUP"; fi

undo(){
  trap - ERR
  echo "Installation failed." >&2
  if [[ -n "$BACKUP" ]]; then echo "Restoring the previous version." >&2; bash "$SRC/deploy/rollback.sh" "$BACKUP" || true
  else systemctl disable --now hfprop.service >/dev/null 2>&1 || true; fi
  exit 1
}
trap undo ERR

id hfprop >/dev/null 2>&1 || useradd --system --home-dir "$LIVE" --no-create-home --shell /usr/sbin/nologin hfprop
install -d -m 0755 "$LIVE"
install -d -o hfprop -g hfprop -m 0750 "$LIVE/data"
[[ -f "$LIVE/.env" ]] || install -o root -g hfprop -m 0640 "$SRC/.env.example" "$LIVE/.env"

[[ -x "$LIVE/.venv/bin/python" ]] || python3 -m venv "$LIVE/.venv"
"$LIVE/.venv/bin/python" -m pip install -q --disable-pip-version-check -r "$SRC/requirements.txt"

systemctl stop hfprop.service 2>/dev/null || true
rm -rf "$LIVE/app" "$LIVE/deploy"
tar -C "$SRC" --exclude=__pycache__ -cf - app deploy requirements.txt .env.example README.md CHANGELOG.md | tar -C "$LIVE" --no-same-owner -xf -
"$LIVE/.venv/bin/python" -m compileall -q "$LIVE/app"
install -m 0644 "$SRC/deploy/hfprop.service" /etc/systemd/system/hfprop.service
systemctl daemon-reload
systemctl enable hfprop.service >/dev/null
systemctl start hfprop.service
bash "$LIVE/deploy/healthcheck.sh"
trap - ERR

if [[ "$CP_BEFORE" != "$(cp_pid)" ]]; then echo "Note: ContestProp restarted during the install. HFProp did not do this; its own deploy timer may have." >&2; fi
PORT="$(sed -n 's/^HFPROP_PORT=\([0-9]\+\).*/\1/p' "$LIVE/.env" | tail -1)"
echo "HFProp is running at http://127.0.0.1:${PORT:-8776}"
echo "It is not public yet. deploy/Caddyfile.example has the Caddy block to add once you approve it."
