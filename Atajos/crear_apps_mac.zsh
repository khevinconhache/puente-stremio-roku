#!/bin/zsh
# Crea las aplicaciones de un toque para la Mac: el receptor, el envío a la tele y los atajos. Se corre una sola vez.
set -e
A="${0:A:h}"; R="${A:h}"; PY="$(command -v python3)"; T="$A/tele.sh"
chmod +x "$T"
app(){ osacompile -o "$1" -e "$2"; echo "  ${1:t}"; }
app "$R/Puente Stremio.app" "try
do shell script \"pkill -f receptor_dlna.py; exec '$PY' -I '$R/receptor_dlna.py' >> '$R/receptor.log' 2>&1\"
end try"
app "$R/Enviar a la tele.app" "try
set salida to do shell script \"'$PY' -I '$R/enviar_a_la_tele.py' 2>&1\"
display notification salida with title \"Enviar a la tele\"
on error mensaje
display dialog mensaje with title \"Enviar a la tele\" buttons {\"OK\"} default button 1 with icon caution
end try"
for par in "Encender:encender" "Apagar:apagar" "Patrones:patrones"; do app "$A/Tele · ${par%%:*}.app" "do shell script \"'$T' ${par##*:}\""; done
app "$A/Tele · Stremio.app" "do shell script \"'$T' encender; sleep 2; '$T' puente\""
app "$A/Tele · Consola.app" "do shell script \"'$T' encender; sleep 2; '$T' switch\""
