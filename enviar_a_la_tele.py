#!/usr/bin/env python3
"""Envía a una Roku TV lo que Stremio está reproduciendo en la Mac.

Uso:
  enviar_a_la_tele.py                   lo que Stremio esté reproduciendo (o un enlace copiado)
  enviar_a_la_tele.py URL               un enlace concreto (http, magnet o infohash)
  enviar_a_la_tele.py --desde 41:30     empieza en ese minuto
  enviar_a_la_tele.py --transcodificar si|no|auto   (auto por defecto)
  enviar_a_la_tele.py --subs URL        subtítulos (srt o vtt)
  enviar_a_la_tele.py --estado          qué está haciendo el Roku
  enviar_a_la_tele.py --detener         vuelve a la pantalla de espera

El Roku necesita el canal «Puente Stremio» instalado en modo desarrollador y
«Control por apps móviles» en Permisivo. Solo usa la biblioteca estándar.
"""
import argparse, hashlib, json, os, re, socket, subprocess, sys, time
import urllib.parse, urllib.request

CARPETA = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(CARPETA, "config.json")
STREMIO = "http://127.0.0.1:11470"
FFPROBE = "/Applications/Stremio.app/Contents/MacOS/ffprobe"
EXT_VIDEO = (".mkv", ".mp4", ".m4v", ".avi", ".mov", ".webm", ".ts", ".wmv")
# Lo que esta tele reproduce sin convertir. Lo demás pasa por el
# transcodificador de Stremio (VideoToolbox) a H.264 + AAC estéreo en HLS.
VIDEO_OK = {"h264"}
AUDIO_OK = {"aac", "mp3", "ac3", "eac3"}
CONTENEDOR_OK = ("mp4", "mov", "matroska")


def avisar(msg):
    print(msg, flush=True)


def http(url, datos=None, metodo=None, espera=10):
    req = urllib.request.Request(url, data=datos, method=metodo)
    if datos is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=espera) as r:
        return r.status, r.read()


def leer_config():
    try:
        with open(CONFIG) as f:
            return json.load(f)
    except Exception:
        return {}


def guardar_config(cfg):
    with open(CONFIG, "w") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def es_roku(ip):
    try:
        _, cuerpo = http(f"http://{ip}:8060/query/device-info", espera=3)
        return b"<device-info>" in cuerpo
    except Exception:
        return False


def buscar_roku():
    cfg = leer_config()
    if cfg.get("roku") and es_roku(cfg["roku"]):
        return cfg["roku"]
    msg = (b'M-SEARCH * HTTP/1.1\r\nHost: 239.255.255.250:1900\r\n'
           b'Man: "ssdp:discover"\r\nST: roku:ecp\r\nMX: 3\r\n\r\n')
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.settimeout(4)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    s.sendto(msg, ("239.255.255.250", 1900))
    try:
        while True:
            datos, _ = s.recvfrom(2048)
            m = re.search(rb"LOCATION:\s*http://([\d.]+):8060", datos, re.I)
            if m and es_roku(m.group(1).decode()):
                cfg["roku"] = m.group(1).decode()
                guardar_config(cfg)
                return cfg["roku"]
    except socket.timeout:
        pass
    sys.exit("No encontré el Roku en la red. ¿Está encendido y en el mismo Wi-Fi?")


def ip_mac(roku):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.connect((roku, 8060))
    return s.getsockname()[0]


def stremio_vivo():
    try:
        http(STREMIO + "/settings", espera=3)
        return True
    except Exception:
        return False


def archivo_principal(stats):
    archivos = (stats or {}).get("files") or []
    videos = [(f.get("length", 0), i) for i, f in enumerate(archivos)
              if str(f.get("name", "")).lower().endswith(EXT_VIDEO)]
    if not videos:
        return None
    return max(videos)[1]


def desde_torrent(infohash, base):
    infohash = infohash.lower()
    cuerpo = json.dumps({"torrent": {"infoHash": infohash}}).encode()
    _, r = http(f"{STREMIO}/{infohash}/create", cuerpo, "POST", espera=60)
    stats = json.loads(r or b"{}")
    for _ in range(30):
        if stats.get("files"):
            break
        time.sleep(2)
        _, r = http(f"{STREMIO}/{infohash}/stats.json")
        stats = json.loads(r or b"{}")
    idx = archivo_principal(stats)
    if idx is None:
        sys.exit("El torrent no trae ningún archivo de video.")
    return f"{base}/{infohash}/{idx}", stats.get("name")


def lo_que_reproduce_stremio(base):
    _, r = http(STREMIO + "/stats.json")
    motores = {k: v for k, v in json.loads(r or b"{}").items() if v}
    if not motores:
        return None, None
    ih, st = max(motores.items(), key=lambda kv: kv[1].get("downloadSpeed", 0))
    idx = archivo_principal(st)
    if idx is None:
        return None, None
    nombre = st["files"][idx].get("name") or st.get("name")
    return f"{base}/{ih}/{idx}", nombre


def portapapeles():
    try:
        return subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=3).stdout.strip()
    except Exception:
        return ""


def resolver_fuente(fuente, base):
    """Devuelve (url_para_el_roku, titulo)."""
    if not fuente:
        url, titulo = lo_que_reproduce_stremio(base)
        if url:
            return url, titulo
        fuente = portapapeles()
        if not re.match(r"^(https?://|magnet:|[0-9a-fA-F]{40}$)", fuente or ""):
            sys.exit("Stremio no está reproduciendo ningún torrent y no hay un enlace copiado.\n"
                     "Pon a reproducir algo en Stremio, o copia el enlace del video, y vuelve a intentarlo.")
    m = re.search(r"btih:([0-9a-fA-F]{40})", fuente) or re.match(r"^([0-9a-fA-F]{40})$", fuente)
    if m:
        return desde_torrent(m.group(1), base)
    # Enlaces del servidor local de Stremio: la tele no ve «127.0.0.1»
    fuente = re.sub(r"^https?://(127\.0\.0\.1|localhost):11470", base, fuente)
    titulo = urllib.parse.unquote(fuente.rstrip("/").split("/")[-1].split("?")[0])
    return fuente, titulo


def sondear(url):
    """Contenedor y códecs según el ffprobe que trae Stremio (o None si no se pudo)."""
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-show_entries",
                            "format=format_name:stream=codec_type,codec_name",
                            "-of", "json", url], capture_output=True, text=True, timeout=90)
        return json.loads(r.stdout)
    except Exception:
        return None


def necesita_conversion(info):
    if not info or not info.get("streams"):
        return True, "no pude leer el formato; lo convierto por seguridad"
    formato = info.get("format", {}).get("format_name", "")
    v = {s["codec_name"] for s in info["streams"] if s.get("codec_type") == "video"}
    a = {s["codec_name"] for s in info["streams"] if s.get("codec_type") == "audio"}
    if not any(c in formato for c in CONTENEDOR_OK):
        return True, f"contenedor {formato}"
    if not v <= VIDEO_OK:
        return True, "video " + ", ".join(sorted(v))
    if a and not (a & AUDIO_OK):
        return True, "audio " + ", ".join(sorted(a))
    return False, f"video {', '.join(sorted(v))}, audio {', '.join(sorted(a)) or 'ninguno'}"


def url_hls(base, url):
    ident = hashlib.sha1(url.encode()).hexdigest()[:16]
    q = urllib.parse.urlencode([("mediaURL", url), ("videoCodecs", "h264"),
                                ("audioCodecs", "aac"), ("maxAudioChannels", "2"),
                                ("maxWidth", "1920")])
    return f"{base}/hlsv2/{ident}/master.m3u8?{q}"


def segundos(texto):
    if not texto:
        return None
    partes = [float(p) for p in texto.split(":")]
    total = 0
    for p in partes:
        total = total * 60 + p
    return int(total)


def app_activa(roku):
    try:
        _, r = http(f"http://{roku}:8060/query/active-app", espera=3)
        return r.decode(errors="replace")
    except Exception:
        return ""


def enviar(roku, params):
    q = urllib.parse.urlencode(params)
    activa = app_activa(roku)
    ruta = "input" if 'id="dev"' in activa else "launch/dev"
    try:
        codigo, _ = http(f"http://{roku}:8060/{ruta}?{q}", b"", "POST")
    except urllib.error.HTTPError as e:
        codigo = e.code
    if codigo == 404:
        sys.exit("El Roku no tiene instalado el canal «Puente Stremio» (modo desarrollador).")
    if codigo == 403:
        sys.exit("El Roku rechazó la orden: «Control por apps móviles» debe estar en Permisivo.")
    if codigo >= 300:
        sys.exit(f"El Roku respondió {codigo}.")


def main():
    ap = argparse.ArgumentParser(description="Envía a la Roku TV lo que reproduce Stremio.")
    ap.add_argument("fuente", nargs="?")
    ap.add_argument("--titulo")
    ap.add_argument("--desde", help="segundos o mm:ss o h:mm:ss")
    ap.add_argument("--transcodificar", choices=["auto", "si", "no"], default="auto")
    ap.add_argument("--subs", help="URL de subtítulos .srt o .vtt")
    ap.add_argument("--estado", action="store_true")
    ap.add_argument("--detener", action="store_true")
    ap.add_argument("--simular", action="store_true", help="muestra lo que mandaría, sin mandarlo")
    a = ap.parse_args()

    roku = buscar_roku()
    if a.estado:
        print(app_activa(roku))
        _, r = http(f"http://{roku}:8060/query/media-player")
        print(r.decode(errors="replace"))
        return
    if a.detener:
        http(f"http://{roku}:8060/keypress/Back", b"", "POST")
        return
    if not stremio_vivo():
        subprocess.run(["open", "-g", "-a", "Stremio"])
        for _ in range(20):
            if stremio_vivo():
                break
            time.sleep(1)
        else:
            sys.exit("No pude arrancar el servidor de Stremio.")

    base = f"http://{ip_mac(roku)}:11470"
    url, titulo = resolver_fuente(a.fuente, base)
    titulo = a.titulo or titulo or "Stremio"

    if a.transcodificar == "si":
        convertir, motivo = True, "pedido a mano"
    elif a.transcodificar == "no" or ".m3u8" in url:
        convertir, motivo = False, "sin convertir"
    else:
        avisar("Revisando el formato del video…")
        convertir, motivo = necesita_conversion(sondear(url))

    destino = url_hls(base, url) if convertir else url
    formato = "hls" if (convertir or ".m3u8" in url) else ("mkv" if url.lower().split("?")[0].endswith(".mkv") else "mp4")
    params = {"contentId": destino, "mediaType": "movie", "titulo": titulo[:120], "formato": formato}
    if a.desde:
        params["desde"] = str(segundos(a.desde))
    if a.subs:
        params["subs"] = f"{base}/subtitles.vtt?" + urllib.parse.urlencode({"from": a.subs})

    if a.simular:
        print(json.dumps(params, indent=2, ensure_ascii=False))
        return
    enviar(roku, params)
    avisar(f"Enviado a la tele: {titulo}")
    avisar(("Convertido a H.264 por Stremio" if convertir else "Directo, sin convertir") + f" ({motivo}).")


if __name__ == "__main__":
    main()
