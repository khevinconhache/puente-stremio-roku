#!/usr/bin/env python3
"""Ejecuta cada escena del control y comprueba con la propia tele que se cumplió.

La tele es el árbitro: después de cada escena se pregunta a la tele qué
aplicación tiene al frente, si está encendida y si está reproduciendo.
Uso: python3 -I pruebas_escenas.py [--sin-apagado]
Deja el resultado en registro/pruebas_AAAA-MM-DD_HHMM.json.
"""
import json, os, re, sys, time, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
SERVICIO = "http://127.0.0.1:8792"
try:
    ROKU = json.load(open(os.path.join(BASE, "config.json"))).get("roku", "")
except Exception:
    ROKU = ""


def get(url, espera=40):
    with urllib.request.urlopen(url, timeout=espera) as r:
        return r.read().decode("utf-8", "replace")


def tele(que):
    return get(f"http://{ROKU}:8060/query/{que}", 6)


def app_activa():
    m = re.search(r'<app id="([^"]+)"', tele("active-app"))
    return m.group(1) if m else "home"


def energia():
    m = re.search(r"<power-mode>(\w+)</power-mode>", tele("device-info"))
    return m.group(1) if m else "?"


def reproductor():
    xml = tele("media-player")
    st = re.search(r'<player[^>]*state="(\w+)"', xml)
    pl = re.search(r'<plugin id="([^"]+)"', xml)
    return (st.group(1) if st else "?"), (pl.group(1) if pl else "?")


def esperar(cond, segundos=12):
    fin = time.time() + segundos
    while time.time() < fin:
        try:
            v = cond()
            if v:
                return v
        except Exception:
            pass
        time.sleep(0.7)
    return False


RESULTADOS = []


def prueba(nombre, accion, verificar, segundos=12):
    t0 = time.time()
    INICIO_T[0] = t0
    try:
        respuesta = accion()
    except Exception as e:
        respuesta = f"error: {e}"
    ok = esperar(verificar, segundos)
    detalle = {"app": app_activa(), "energia": energia(), "reproductor": "/".join(reproductor())}
    RESULTADOS.append({"prueba": nombre, "ok": bool(ok), "segundos": round(time.time() - t0, 1),
                       "respuesta": respuesta, "tele": detalle})
    print(f"{'✔' if ok else '✘'} {nombre:<34} {round(time.time() - t0, 1):>5} s   {detalle}", flush=True)


def escena(n):
    return lambda: json.loads(get(f"{SERVICIO}/escena/{n}"))


def main():
    sin_apagado = "--sin-apagado" in sys.argv
    solo_energia = "--solo-energia" in sys.argv
    print(f"Tele {ROKU} · servicio {SERVICIO}\n")
    if not solo_energia:
        escenas()
    if not sin_apagado:
        energia_pruebas()
    return informe()


def escenas():
    prueba("servicio responde y ve la tele", lambda: json.loads(get(f"{SERVICIO}/estado")),
           lambda: json.loads(get(f"{SERVICIO}/estado")).get("conectado"), 5)
    prueba("patrones (video desde el canal)", escena("patrones"),
           lambda: app_activa() == "dev" and reproductor()[0] == "play", 15)
    prueba("ficha técnica", escena("ficha"), lambda: app_activa() == "dev", 8)
    prueba("Netflix", escena("netflix"), lambda: app_activa() == "12", 20)
    prueba("YouTube", escena("youtube"), lambda: app_activa() == "837", 20)
    prueba("YouTube: video exacto (enlace)", lambda: json.loads(get(f"{SERVICIO}/youtube?v=https://youtu.be/aqz-KE-bpKQ")),
           lambda: app_activa() == "837" and reproductor()[0] in ("play", "buffer"), 30)
    prueba("Switch (HDMI 2)", escena("switch"), lambda: app_activa() == "tvinput.hdmi2", 12)
    # sin canales de antena sintonizados, Roku abre su guía de TV en vivo (app 282116)
    prueba("TV en vivo", escena("tv"), lambda: app_activa() in ("tvinput.dtv", "282116"), 12)
    prueba("Stremio (canal Puente)", escena("stremio"), lambda: app_activa() == "dev", 12)


def energia_pruebas():
    prueba("apagar", escena("apagar"), lambda: energia() != "PowerOn", 15)
    prueba("encender por red (recién apagada)", escena("encender"), lambda: energia() == "PowerOn", 30)
    time.sleep(3)
    prueba("temporizador de 1 minuto", lambda: json.loads(get(f"{SERVICIO}/temporizador/1")),
           lambda: energia() != "PowerOn" and time.time() - INICIO_T[0] > 50, 90)
    time.sleep(8)
    prueba("encender y volver al Puente", escena("stremio"),
           lambda: energia() == "PowerOn" and app_activa() == "dev", 30)


INICIO_T = [0]


def informe():
    eventos = os.path.join(BASE, "registro", time.strftime("eventos_%Y-%m-%d.jsonl"))
    n = sum(1 for _ in open(eventos)) if os.path.exists(eventos) else 0
    ok = sum(r["ok"] for r in RESULTADOS)
    print(f"\n{ok} de {len(RESULTADOS)} pruebas aprobadas · {n} eventos registrados hoy")
    os.makedirs(os.path.join(BASE, "registro"), exist_ok=True)
    with open(os.path.join(BASE, "registro", time.strftime("pruebas_%Y-%m-%d_%H%M.json")), "w") as f:
        json.dump({"aprobadas": ok, "total": len(RESULTADOS), "eventos_hoy": n, "pruebas": RESULTADOS},
                  f, ensure_ascii=False, indent=2)
    return 0 if ok == len(RESULTADOS) else 1


if __name__ == "__main__":
    sys.exit(main())
