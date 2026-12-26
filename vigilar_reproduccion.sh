#!/bin/zsh
# Registra cada 30 s el estado del Roku durante N minutos (30 por defecto) y resume cortes.
AQUI="${0:A:h}"
ROKU=$(python3 -I -c 'import json;print(json.load(open("'$AQUI'/config.json"))["roku"])')
MIN=${1:-30}; LOG=$AQUI/vigilancia_$(date +%Y%m%d_%H%M).log
prev=-1; atascos=0; errores=0
for i in $(seq 1 $((MIN*2))); do
  x=$(curl -s -m 5 http://$ROKU:8060/query/media-player)
  st=$(echo "$x" | grep -o 'player state="[a-z]*"' | cut -d'"' -f2)
  pos=$(echo "$x" | grep -o '<position>[0-9]*' | grep -o '[0-9]*$')
  err=$(echo "$x" | grep -o 'error="[a-z]*"' | cut -d'"' -f2)
  [[ "$err" == "true" ]] && errores=$((errores+1))
  [[ "$st" == "play" && -n "$pos" && "$pos" == "$prev" ]] && atascos=$((atascos+1))
  echo "$(date +%H:%M:%S) estado=$st posicion_s=$(( ${pos:-0}/1000 )) error=$err" >> $LOG
  prev=${pos:-$prev}
  sleep 30
done
echo "RESUMEN: ${MIN} min, muestras=$((MIN*2)), atascos=$atascos, errores=$errores" | tee -a $LOG
