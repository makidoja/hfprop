#!/usr/bin/env bash
# Backs up code, settings and database. Prints the archive path on the last line. Keeps five.
set -Eeuo pipefail
LIVE=/opt/hfprop; DEST=/var/backups/hfprop
[[ $EUID -eq 0 ]] || { echo "Run this with sudo." >&2; exit 1; }
[[ -d "$LIVE/app" ]] || { echo "HFProp is not installed." >&2; exit 1; }
umask 077; mkdir -p "$DEST"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
mkdir "$TMP/data"
if [[ -f "$LIVE/data/hfprop.sqlite3" ]]; then
  python3 - "$LIVE/data/hfprop.sqlite3" "$TMP/data/hfprop.sqlite3" <<'PY'
import sqlite3, sys
src, dst = sqlite3.connect(sys.argv[1]), sqlite3.connect(sys.argv[2])
src.backup(dst); src.close(); dst.close()
PY
fi
OUT="$DEST/hfprop-$(date -u +%Y%m%dT%H%M%SZ).tar.gz"
tar -C "$LIVE" --exclude=__pycache__ -cf "$TMP/all.tar" app deploy requirements.txt .env
tar -C "$TMP" -rf "$TMP/all.tar" data
gzip -c "$TMP/all.tar" > "$OUT"
ls -1t "$DEST"/hfprop-*.tar.gz | tail -n +6 | xargs -r rm -f --
echo "$OUT"
