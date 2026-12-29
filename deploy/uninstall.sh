#!/usr/bin/env bash
# Stops and removes the service. Leaves /opt/hfprop and backups in place for you to delete.
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo "Run this with sudo." >&2; exit 1; }
systemctl disable --now hfprop.service 2>/dev/null || true
rm -f /etc/systemd/system/hfprop.service
systemctl daemon-reload
echo "HFProp is stopped and disabled. Files remain in /opt/hfprop and /var/backups/hfprop."
