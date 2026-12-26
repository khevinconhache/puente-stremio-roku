#!/bin/zsh
# Acciones de un toque para una Roku TV por ECP.  Uso: tele.sh <accion>
R=$(/usr/bin/sed -nE 's/.*"roku": *"([^"]+)".*/\1/p' "${0:A:h:h}/config.json" 2>/dev/null)
[[ -n "$R" ]] || { echo "No sé cuál es la tele. Copiá config.ejemplo.json como config.json y poné su dirección."; exit 1; }
B="http://$R:8060"
k(){ /usr/bin/curl -s -m 4 -d '' "$B/keypress/$1"; }
l(){ /usr/bin/curl -s -m 6 -d '' "$B/launch/$1${2:+?$2}"; }
case "$1" in
  encender)  k PowerOn ;;
  apagar)    k PowerOff ;;
  switch)    l tvinput.hdmi2 ;;
  hdmi1)     l tvinput.hdmi1 ;;
  hdmi3)     l tvinput.hdmi3 ;;
  tv)        l tvinput.dtv ;;
  puente)    l dev ;;
  patrones)  l dev "contentId=puente:patrones&mediaType=movie" ;;
  ficha)     l dev "contentId=puente:ficha&mediaType=movie" ;;
  netflix)   l 12 ;;
  youtube)   l 837 ;;
  prime)     l 13 ;;
  disney)    l 291097 ;;
  hbo)       l 61322 ;;
  spotify)   l 22297 ;;
  estrella)  k Info ;;
  inicio)    k Home ;;
  atras)     k Back ;;
  subir)     k VolumeUp ;;
  bajar)     k VolumeDown ;;
  silencio)  k VolumeMute ;;
  *) echo "acción desconocida: $1"; exit 1 ;;
esac
