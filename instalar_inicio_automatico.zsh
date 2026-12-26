#!/bin/zsh
# Deja el receptor «Tele Roku» arrancando solo cada vez que inicias sesión en la Mac.
# Para quitarlo:  launchctl bootout gui/$(id -u)/local.puente-stremio-roku && rm ~/Library/LaunchAgents/local.puente-stremio-roku.plist
set -e
AQUI="${0:A:h}"
P="$HOME/Library/LaunchAgents/local.puente-stremio-roku.plist"
PY="$(command -v python3)"
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$P" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>local.puente-stremio-roku</string>
  <key>ProgramArguments</key>
  <array><string>$PY</string><string>-I</string><string>$AQUI/receptor_dlna.py</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>20</integer>
  <key>StandardOutPath</key><string>$AQUI/receptor.log</string>
  <key>StandardErrorPath</key><string>$AQUI/receptor.log</string>
</dict>
</plist>
EOF
pkill -f receptor_dlna.py 2>/dev/null || true
launchctl bootout "gui/$(id -u)/local.puente-stremio-roku" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$P"
sleep 5
if pgrep -f receptor_dlna.py >/dev/null; then
  echo "Listo: «Tele Roku» arrancará sola cada vez que inicies sesión."
else
  echo "No arrancó. Revisa $AQUI/receptor.log"
fi
