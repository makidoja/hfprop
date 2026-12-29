#!/usr/bin/env bash
# Read-only compatibility check. Changes nothing. Exits 1 if HFProp should not be installed.
set -uo pipefail
PORT="${HFPROP_PORT:-8776}"
CP="${HFPROP_CONTESTPROP_URL:-http://127.0.0.1:8775}"
[[ -r /opt/hfprop/.env ]] && PORT="$(sed -n 's/^HFPROP_PORT=\([0-9]\+\).*/\1/p' /opt/hfprop/.env | tail -1)" && PORT="${PORT:-8776}"
bad=0
ok(){ printf '  ok    %s\n' "$*"; }
warn(){ printf '  warn  %s\n' "$*"; }
fail(){ printf '  FAIL  %s\n' "$*"; bad=1; }

echo "HFProp pre-deployment check"
if python3 -c 'import sys; raise SystemExit(sys.version_info < (3,10))' 2>/dev/null; then ok "$(python3 -V)"; else fail "Python 3.10 or newer is required"; fi
python3 -c 'import venv, ensurepip' 2>/dev/null && ok "Python venv support" || fail "Python venv support is missing (apt install python3-venv)"
for c in curl tar systemctl; do command -v "$c" >/dev/null && ok "$c" || fail "$c is missing"; done

if command -v ss >/dev/null; then
  owner="$(ss -ltnpH "sport = :$PORT" 2>/dev/null)"
  if [[ -z "$owner" ]]; then ok "port $PORT is free"
  elif systemctl is-active --quiet hfprop.service 2>/dev/null; then ok "port $PORT is in use by the running HFProp"
  else fail "port $PORT is taken: $owner"; echo "        Listening ports:"; ss -ltnH | awk '{print "          "$4}' | sort -u; fi
else warn "ss is not available, so port $PORT was not checked"; fi

free_mb="$(df -Pm /opt 2>/dev/null | awk 'NR==2{print $4}')"
[[ "${free_mb:-0}" -ge 300 ]] && ok "${free_mb} MB free on /opt" || fail "need 300 MB free on /opt, found ${free_mb:-unknown}"
mem="$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)"
[[ "$mem" -ge 200 ]] && ok "${mem} MB memory available" || warn "only ${mem} MB memory available"

if body="$(curl -fsS --max-time 5 "$CP/api/health" 2>/dev/null)"; then
  ok "ContestProp $(python3 -c 'import json,sys; print(json.load(sys.stdin).get("version"))' <<<"$body") answers at $CP"
  if curl -fsS --max-time 50 "$CP/api/live?locator=IO92" 2>/dev/null | python3 -c '
import json, sys
d = json.load(sys.stdin)
missing = [k for k in ("generated_at", "source", "bands", "regions", "openings", "feeds", "space_weather", "solar") if k not in d]
sys.exit(f"missing {missing}" if missing else 0)'; then ok "ContestProp /api/live has the fields HFProp needs"; else fail "ContestProp /api/live is not in the expected form"; fi
else warn "ContestProp does not answer at $CP. HFProp will install but show only 60/30/17/12 m, grey line and basic solar data"; fi
for u in https://db1.wspr.live/ https://services.swpc.noaa.gov/text/wwv.txt; do
  curl -sS -o /dev/null --max-time 10 "$u" 2>/dev/null && ok "can reach $u" || warn "cannot reach $u"; done
[[ $bad -eq 0 ]] && echo "Ready to install." || echo "Fix the FAIL lines first. Nothing has been changed."
exit $bad
