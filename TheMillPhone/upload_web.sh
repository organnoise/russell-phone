#!/bin/bash
# Upload web files to The Mill Phone SD card via WebDAV
# Edit HOST to switch between AP (192.168.4.1) and home WiFi (themillphone.local)

HOST="themillphone.local"
PORT=8080
WEB_DIR="$(dirname "$0")/SD card/web"

echo ""
echo "── Uploading web files to SD card ──────────────────────────────"
ALL_OK=true

for FILE in index.html style.css app.js; do
  LOCAL="$WEB_DIR/$FILE"
  REMOTE="http://$HOST:$PORT/web/$FILE"

  if [ ! -f "$LOCAL" ]; then
    echo "  ✗  $FILE  (not found: $LOCAL)"
    ALL_OK=false
    continue
  fi

  CODE=$(curl -s --connect-timeout 15 --max-time 60 \
    -o /dev/null -w "%{http_code}" \
    -T "$LOCAL" "$REMOTE")

  if [[ "$CODE" == "200" || "$CODE" == "201" || "$CODE" == "204" ]]; then
    echo "  ✓  $FILE"
  else
    echo "  ✗  $FILE  (HTTP ${CODE:-000} — is device reachable at $HOST?)"
    ALL_OK=false
  fi
done

echo ""
if $ALL_OK; then
  echo "  Done.  Open http://$HOST to verify."
else
  echo "  Some files failed.  Check device is on and reachable at $HOST:$PORT"
fi
echo ""
