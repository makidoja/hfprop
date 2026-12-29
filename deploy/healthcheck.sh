#!/usr/bin/env bash
# Waits up to 30 seconds for HFProp to answer, then prints its state.
set -uo pipefail
PORT="$(sed -n 's/^HFPROP_PORT=\([0-9]\+\).*/\1/p' /opt/hfprop/.env 2>/dev/null | tail -1)"
URL="http://127.0.0.1:${PORT:-8776}"
for _ in $(seq 1 30); do
  if body="$(curl -fsS --max-time 3 "$URL/api/health" 2>/dev/null)" && python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(not (d.get("ok") is True and d.get("service")=="hfprop"))' <<<"$body"; then
    echo "$body" | python3 -m json.tool; exit 0
  fi
  sleep 1
done
echo "HFProp is not answering at $URL. See: journalctl -u hfprop -n 50" >&2
exit 1
