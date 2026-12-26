#!/usr/bin/env python3
"""Receptor DLNA «Tele Roku».

Se anuncia en la red como un televisor DLNA. Cuando el botón de transmitir de
Stremio lo elige, recibe la orden, saca de ella el video original y el minuto,
y lo manda al canal «Puente Stremio» del Roku (directo o convertido a HLS por el
servidor de Stremio). Traduce pausa, reanudar y detener a teclas del Roku e
informa a Stremio el estado y la posición.

Solo usa la biblioteca estándar (sin xml.etree, que está roto en este Python).
"""
import html, json, os, re, socket, struct, sys, threading, time, uuid
import urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import enviar_a_la_tele as E  # noqa: E402
import conversor_hls as H  # noqa: E402

CONV = None

NOMBRE = "Tele Roku"
PUERTO = 8791
UDN = "uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, "puente-stremio-roku"))
TIPO = "urn:schemas-upnp-org:device:MediaRenderer:1"
SERVICIOS = {
    "AVTransport": "urn:schemas-upnp-org:service:AVTransport:1",
    "ConnectionManager": "urn:schemas-upnp-org:service:ConnectionManager:1",
    "RenderingControl": "urn:schemas-upnp-org:service:RenderingControl:1",
}
ACCIONES = {
    "AVTransport": {
        "SetAVTransportURI": (["InstanceID", "CurrentURI", "CurrentURIMetaData"], []),
        "Play": (["InstanceID", "Speed"], []),
        "Pause": (["InstanceID"], []),
        "Stop": (["InstanceID"], []),
        "Seek": (["InstanceID", "Unit", "Target"], []),
        "GetPositionInfo": (["InstanceID"], ["Track", "TrackDuration", "TrackMetaData", "TrackURI",
                                             "RelTime", "AbsTime", "RelCount", "AbsCount"]),
        "GetMediaInfo": (["InstanceID"], ["NrTracks", "MediaDuration", "CurrentURI", "CurrentURIMetaData",
                                          "NextURI", "NextURIMetaData", "PlayMedium", "RecordMedium", "WriteStatus"]),
        "GetTransportInfo": (["InstanceID"], ["CurrentTransportState", "CurrentTransportStatus", "CurrentSpeed"]),
    },
    "ConnectionManager": {
        "GetProtocolInfo": ([], ["Source", "Sink"]),
        "GetCurrentConnectionIDs": ([], ["ConnectionIDs"]),
    },
    "RenderingControl": {
        "GetVolume": (["InstanceID", "Channel"], ["CurrentVolume"]),
        "SetVolume": (["InstanceID", "Channel", "DesiredVolume"], []),
        "GetMute": (["InstanceID", "Channel"], ["CurrentMute"]),
        "SetMute": (["InstanceID", "Channel", "DesiredMute"], []),
    },
}
SINK = ",".join(f"http-get:*:{m}:*" for m in (
    "video/mp4", "video/x-mkv", "video/x-matroska", "video/mpeg", "application/vnd.apple.mpegurl", "video/*"))


def registro(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


class Estado:
    def __init__(self):
        self.lock = threading.Lock()
        self.uri = ""
        self.fuente = None      # url original que el Roku puede pedir
        self.inicio = 0.0       # segundo desde el que se pidió
        self.subs = None
        self.titulo = "Stremio"
        self.transporte = "NO_MEDIA_PRESENT"
        self.posicion = 0.0     # relativa a self.inicio
        self.duracion = 0.0
        self.pendiente = False
        self.suscriptores = {}  # sid -> (callback, seq, vence)


EST = Estado()
ROKU = None
IP_MAC = None


# ---------- traducción de la orden de Stremio ----------

def a_red_local(url):
    return re.sub(r"^http://(127\.0\.0\.1|localhost)(:\d+)?", lambda m: f"http://{IP_MAC}{m.group(2) or ''}", url)


def interpretar(uri, metadata):
    """Del URI de Stremio (…/transcode.mp4?video=…&time=…) saca fuente, minuto y subtítulos."""
    p = urllib.parse.urlparse(uri)
    q = urllib.parse.parse_qs(p.query)
    fuente = q.get("video", [uri])[0]
    inicio = float(q.get("time", ["0"])[0] or 0)
    subs = q.get("subtitles", [None])[0] or None
    m = re.search(r"<dc:title>(.*?)</dc:title>", html.unescape(metadata or ""))
    titulo = m.group(1) if m else "Stremio"
    if titulo == "Video by Stremio":
        titulo = urllib.parse.unquote(fuente.rstrip("/").split("/")[-1].split("?")[0]) or "Stremio"
    return a_red_local(fuente), inicio, subs, titulo


def modo_preferido():
    m = E.leer_config().get("modo", "ajustar")
    return m if m in H.MODOS else "ajustar"


def guardar_modo(modo):
    cfg = E.leer_config()
    if cfg.get("modo") != modo:
        cfg["modo"] = modo
        E.guardar_config(cfg)
        registro(f"modo de imagen preferido: {modo}")


def titulo_limpio(fuente, titulo):
    m = re.search(r":11470/([0-9a-f]{40})/(\d+)", fuente)
    if m:
        try:
            _, r = E.http(f"http://127.0.0.1:11470/{m.group(1)}/stats.json", espera=5)
            archivos = json.loads(r).get("files") or []
            titulo = archivos[int(m.group(2))]["name"]
        except Exception:
            pass
    titulo = re.sub(r"\.(mkv|mp4|avi|m4v|webm|ts)$", "", titulo or "", flags=re.I)
    titulo = re.sub(r"[._]+", " ", titulo)
    titulo = re.split(r"\s(?:19|20)\d\d\s|\s(?:2160|1080|720|480)p", titulo)[0] if re.search(r"\s(?:19|20)\d\d\s", titulo) else titulo
    return titulo.strip() or "Stremio"


def mandar_al_roku(fuente, inicio, subs, titulo):
    try:
        titulo = titulo_limpio(fuente, titulo)
        fid = CONV.preparar(fuente)
        CONV.cerrar_todo_menos(fid)
        modo = modo_preferido()
        destino = f"http://{IP_MAC}:{PUERTO}/hls/{fid}/{modo}/index.m3u8"
        params = {"contentId": destino, "mediaType": "movie", "titulo": titulo[:120], "formato": "hls"}
        if inicio:
            params["desde"] = str(int(inicio))
        if subs:
            params["subs"] = f"http://{IP_MAC}:11470/subtitles.vtt?" + urllib.parse.urlencode({"from": subs})
        E.enviar(ROKU, params)
        registro(f"enviado al Roku: {titulo} ({modo}) desde {int(inicio)} s")
    except SystemExit as e:
        registro(f"fallo al enviar: {e}")
        with EST.lock:
            EST.transporte = "STOPPED"
    except Exception as e:
        registro(f"fallo al enviar: {e!r}")
        with EST.lock:
            EST.transporte = "STOPPED"


def roku_media():
    try:
        _, r = E.http(f"http://{ROKU}:8060/query/media-player", espera=3)
        x = r.decode(errors="replace")
    except Exception:
        return None, 0, 0
    st = re.search(r'<player state="(\w+)"', x)
    pos = re.search(r"<position>(\d+)", x)
    dur = re.search(r"<duration>(\d+)", x)
    plugin = 'id="dev"' in x
    return (st.group(1) if st and plugin else "close"), (int(pos.group(1)) / 1000 if pos else 0), (int(dur.group(1)) / 1000 if dur else 0)


def tecla(nombre):
    try:
        E.http(f"http://{ROKU}:8060/keypress/{nombre}", b"", "POST", espera=3)
    except Exception as e:
        registro(f"tecla {nombre} falló: {e!r}")


# ---------- acciones UPnP ----------

def hms(seg):
    seg = max(0, int(seg))
    return f"{seg // 3600:02d}:{seg % 3600 // 60:02d}:{seg % 60:02d}"


def a_segundos(t):
    try:
        partes = [float(x) for x in t.split(":")]
        s = 0
        for x in partes:
            s = s * 60 + x
        return s
    except Exception:
        return 0


def accion(servicio, nombre, args):
    if servicio == "AVTransport":
        if nombre == "SetAVTransportURI":
            fuente, inicio, subs, titulo = interpretar(args.get("CurrentURI", ""), args.get("CurrentURIMetaData", ""))
            with EST.lock:
                EST.uri = args.get("CurrentURI", "")
                EST.fuente, EST.inicio, EST.subs, EST.titulo = fuente, inicio, subs, titulo
                EST.posicion, EST.pendiente, EST.transporte = 0, True, "STOPPED"
            registro(f"Stremio pide: {titulo} ({fuente[:90]}) desde {int(inicio)} s")
            return {}
        if nombre == "Play":
            with EST.lock:
                pendiente = EST.pendiente
                EST.pendiente = False
                datos = (EST.fuente, EST.inicio, EST.subs, EST.titulo)
            if pendiente and datos[0]:
                with EST.lock:
                    EST.transporte = "TRANSITIONING"
                threading.Thread(target=mandar_al_roku, args=datos, daemon=True).start()
            elif roku_media()[0] == "pause":
                tecla("Play")
            return {}
        if nombre == "Pause":
            if roku_media()[0] == "play":
                tecla("Play")
            return {}
        if nombre == "Stop":
            with EST.lock:
                EST.pendiente = False
            if roku_media()[0] in ("play", "pause", "buffer", "startup"):
                tecla("Back")
            with EST.lock:
                EST.transporte = "STOPPED"
            return {}
        if nombre == "Seek":
            destino = a_segundos(args.get("Target", "0")) + EST.inicio
            with EST.lock:
                datos = (EST.fuente, destino, EST.subs, EST.titulo)
                EST.inicio, EST.posicion, EST.transporte = destino, 0, "TRANSITIONING"
            if datos[0]:
                threading.Thread(target=mandar_al_roku, args=datos, daemon=True).start()
            return {}
        if nombre == "GetPositionInfo":
            with EST.lock:
                return {"Track": "1", "TrackDuration": hms(EST.duracion), "TrackMetaData": "", "TrackURI": EST.uri,
                        "RelTime": hms(EST.posicion), "AbsTime": hms(EST.posicion),
                        "RelCount": "2147483647", "AbsCount": "2147483647"}
        if nombre == "GetMediaInfo":
            with EST.lock:
                return {"NrTracks": "1", "MediaDuration": hms(EST.duracion), "CurrentURI": EST.uri,
                        "CurrentURIMetaData": "", "NextURI": "", "NextURIMetaData": "",
                        "PlayMedium": "NETWORK", "RecordMedium": "NOT_IMPLEMENTED", "WriteStatus": "NOT_IMPLEMENTED"}
        if nombre == "GetTransportInfo":
            with EST.lock:
                return {"CurrentTransportState": EST.transporte, "CurrentTransportStatus": "OK", "CurrentSpeed": "1"}
    if servicio == "ConnectionManager":
        if nombre == "GetProtocolInfo":
            return {"Source": "", "Sink": SINK}
        if nombre == "GetCurrentConnectionIDs":
            return {"ConnectionIDs": "0"}
    if servicio == "RenderingControl":
        if nombre == "GetVolume":
            return {"CurrentVolume": "100"}
        if nombre == "GetMute":
            return {"CurrentMute": "0"}
        if nombre in ("SetVolume", "SetMute"):
            return {}  # el volumen se maneja con el control de la tele
    raise KeyError(nombre)


# ---------- XML ----------

def descripcion():
    servicios = "".join(f"""
      <service><serviceType>{t}</serviceType><serviceId>urn:upnp-org:serviceId:{n}</serviceId>
        <SCPDURL>/{n}.xml</SCPDURL><controlURL>/ctl/{n}</controlURL><eventSubURL>/evt/{n}</eventSubURL></service>"""
                        for n, t in SERVICIOS.items())
    return f"""<?xml version="1.0" encoding="utf-8"?>
<root xmlns="urn:schemas-upnp-org:device-1-0">
  <specVersion><major>1</major><minor>0</minor></specVersion>
  <device>
    <deviceType>{TIPO}</deviceType>
    <friendlyName>{NOMBRE}</friendlyName>
    <manufacturer>Puente Stremio</manufacturer>
    <modelName>Roku via Mac</modelName>
    <modelNumber>1</modelNumber>
    <UDN>{UDN}</UDN>
    <serviceList>{servicios}
    </serviceList>
  </device>
</root>"""


def scpd(servicio):
    acciones, variables = [], set()
    for nombre, (ent, sal) in ACCIONES[servicio].items():
        args = "".join(f"<argument><name>{a}</name><direction>in</direction><relatedStateVariable>A_ARG_{a}</relatedStateVariable></argument>" for a in ent)
        args += "".join(f"<argument><name>{a}</name><direction>out</direction><relatedStateVariable>A_ARG_{a}</relatedStateVariable></argument>" for a in sal)
        variables.update(ent + sal)
        acciones.append(f"<action><name>{nombre}</name><argumentList>{args}</argumentList></action>")
    estado = "".join(f'<stateVariable sendEvents="no"><name>A_ARG_{v}</name><dataType>string</dataType></stateVariable>' for v in sorted(variables))
    estado += '<stateVariable sendEvents="yes"><name>LastChange</name><dataType>string</dataType></stateVariable>'
    return f"""<?xml version="1.0" encoding="utf-8"?>
<scpd xmlns="urn:schemas-upnp-org:service-1-0"><specVersion><major>1</major><minor>0</minor></specVersion>
<actionList>{''.join(acciones)}</actionList><serviceStateTable>{estado}</serviceStateTable></scpd>"""


def respuesta_soap(servicio, nombre, salida):
    cuerpo = "".join(f"<{k}>{html.escape(str(v))}</{k}>" for k, v in salida.items())
    return f"""<?xml version="1.0" encoding="utf-8"?>
<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">
<s:Body><u:{nombre}Response xmlns:u="{SERVICIOS[servicio]}">{cuerpo}</u:{nombre}Response></s:Body></s:Envelope>"""


def falla_soap(codigo, texto):
    return f"""<?xml version="1.0" encoding="utf-8"?>
<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">
<s:Body><s:Fault><faultcode>s:Client</faultcode><faultstring>UPnPError</faultstring><detail>
<UPnPError xmlns="urn:schemas-upnp-org:control-1-0"><errorCode>{codigo}</errorCode><errorDescription>{texto}</errorDescription></UPnPError>
</detail></s:Fault></s:Body></s:Envelope>"""


def leer_args(xml):
    m = re.search(r"<(?:\w+:)?(\w+)[^>]*xmlns:\w+=\"urn:schemas-upnp-org:service:[^\"]+\"[^>]*>(.*?)</(?:\w+:)?\1>", xml, re.S)
    if not m:
        return None, {}
    nombre, interior = m.group(1), m.group(2)
    args = {}
    for k, v in re.findall(r"<(\w+)(?:\s[^>]*)?>(.*?)</\1>", interior, re.S):
        args[k] = html.unescape(v)
    for k in re.findall(r"<(\w+)(?:\s[^>]*)?/>", interior):
        args.setdefault(k, "")
    return nombre, args


# ---------- eventos (GENA) ----------

def notificar(sid=None):
    with EST.lock:
        cambio = (f'<Event><InstanceID val="0"><TransportState val="{EST.transporte}"/>'
                  f'<CurrentTrackPosition val="{int(EST.posicion)}"/><RelativeTimePosition val="{hms(EST.posicion)}"/>'
                  f'<CurrentMediaDuration val="{hms(EST.duracion)}"/><CurrentVolume val="100"/></InstanceID></Event>')
        objetivos = [(s, d) for s, d in EST.suscriptores.items() if sid in (None, s)]
    cuerpo = ('<?xml version="1.0" encoding="utf-8"?><e:propertyset xmlns:e="urn:schemas-upnp-org:event-1-0">'
              f'<e:property><LastChange>{html.escape(cambio)}</LastChange></e:property></e:propertyset>').encode()
    for s, (callback, seq, vence) in objetivos:
        if vence < time.time():
            with EST.lock:
                EST.suscriptores.pop(s, None)
            continue
        req = urllib.request.Request(callback, data=cuerpo, method="NOTIFY")
        for k, v in {"Content-Type": 'text/xml; charset="utf-8"', "NT": "upnp:event", "NTS": "upnp:propchange",
                     "SID": s, "SEQ": str(seq)}.items():
            req.add_header(k, v)
        try:
            urllib.request.urlopen(req, timeout=3).read()
        except Exception:
            pass
        with EST.lock:
            if s in EST.suscriptores:
                EST.suscriptores[s] = (callback, seq + 1, vence)


def vigilante():
    """Lee el Roku cada 2 s y avisa a Stremio cuando algo cambia (y cada 6 s la posición)."""
    previo, ultimo = None, 0
    mapa = {"play": "PLAYING", "pause": "PAUSED_PLAYBACK", "buffer": "TRANSITIONING", "startup": "TRANSITIONING",
            "open": "TRANSITIONING"}
    while True:
        st, pos, dur = roku_media()
        with EST.lock:
            if st in mapa:
                EST.transporte = mapa[st]
                EST.posicion = max(0.0, pos - EST.inicio)
                if dur:
                    EST.duracion = dur
            elif EST.transporte in ("PLAYING", "PAUSED_PLAYBACK"):
                EST.transporte = "STOPPED"
            actual = EST.transporte
        if actual != previo or time.time() - ultimo > 6:
            notificar()
            previo, ultimo = actual, time.time()
        time.sleep(2)


# ---------- HTTP ----------

class Manejador(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def responder(self, codigo, cuerpo=b"", tipo='text/xml; charset="utf-8"', extra=None):
        if isinstance(cuerpo, str):
            cuerpo = cuerpo.encode()
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Server", "macOS UPnP/1.0 PuenteStremio/1.0")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):
        ruta = self.path.split("?")[0]
        m = re.match(r"^/hls/([0-9a-f]{10})/(\w+)/(index\.m3u8|seg(\d{5})\.ts)$", ruta)
        if m:
            return self.servir_hls(m.group(1), m.group(2), m.group(4))
        if ruta == "/description.xml":
            return self.responder(200, descripcion())
        m = re.match(r"^/(\w+)\.xml$", ruta)
        if m and m.group(1) in SERVICIOS:
            return self.responder(200, scpd(m.group(1)))
        self.responder(404)

    def servir_hls(self, fid, modo, numero):
        sesion = CONV.sesion(fid, modo)
        if sesion is None:
            return self.responder(404, b"", "text/plain")
        if numero is None:
            guardar_modo(modo)
            return self.responder(200, sesion.lista(), "application/vnd.apple.mpegurl")
        archivo = sesion.segmento(int(numero))
        if not archivo:
            return self.responder(503, b"", "text/plain")
        try:
            with open(archivo, "rb") as f:
                datos = f.read()
        except OSError:
            return self.responder(503, b"", "text/plain")
        self.responder(200, datos, "video/mp2t")

    def do_POST(self):
        m = re.match(r"^/ctl/(\w+)$", self.path)
        largo = int(self.headers.get("Content-Length", 0))
        xml = self.rfile.read(largo).decode("utf-8", "replace")
        if not m or m.group(1) not in SERVICIOS:
            return self.responder(404)
        servicio = m.group(1)
        nombre, args = leer_args(xml)
        try:
            salida = accion(servicio, nombre, args)
        except KeyError:
            return self.responder(500, falla_soap(401, "Invalid Action"))
        except Exception as e:
            registro(f"error en {nombre}: {e!r}")
            return self.responder(500, falla_soap(501, "Action Failed"))
        self.responder(200, respuesta_soap(servicio, nombre, salida))

    def do_SUBSCRIBE(self):
        sid = self.headers.get("SID")
        if sid and sid in EST.suscriptores:
            cb, seq, _ = EST.suscriptores[sid]
            EST.suscriptores[sid] = (cb, seq, time.time() + 300)
            return self.responder(200, extra={"SID": sid, "TIMEOUT": "Second-300"})
        cb = re.search(r"<([^>]+)>", self.headers.get("CALLBACK", ""))
        if not cb:
            return self.responder(412)
        sid = "uuid:" + str(uuid.uuid4())
        with EST.lock:
            EST.suscriptores[sid] = (cb.group(1), 0, time.time() + 300)
        self.responder(200, extra={"SID": sid, "TIMEOUT": "Second-300"})
        threading.Timer(0.5, notificar, args=(sid,)).start()

    def do_UNSUBSCRIBE(self):
        with EST.lock:
            EST.suscriptores.pop(self.headers.get("SID"), None)
        self.responder(200)


# ---------- SSDP ----------

def ssdp_respuesta(st):
    usn = UDN if st == UDN else f"{UDN}::{st}"
    return (f"HTTP/1.1 200 OK\r\nCACHE-CONTROL: max-age=1800\r\nEXT:\r\n"
            f"LOCATION: http://{IP_MAC}:{PUERTO}/description.xml\r\nSERVER: macOS UPnP/1.0 PuenteStremio/1.0\r\n"
            f"ST: {st}\r\nUSN: {usn}\r\n\r\n").encode()


def ssdp_anuncios(s):
    for nt in ("upnp:rootdevice", UDN, TIPO, *SERVICIOS.values()):
        usn = UDN if nt == UDN else f"{UDN}::{nt}"
        msg = (f"NOTIFY * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nCACHE-CONTROL: max-age=1800\r\n"
               f"LOCATION: http://{IP_MAC}:{PUERTO}/description.xml\r\nNT: {nt}\r\nNTS: ssdp:alive\r\n"
               f"SERVER: macOS UPnP/1.0 PuenteStremio/1.0\r\nUSN: {usn}\r\n\r\n").encode()
        try:
            s.sendto(msg, ("239.255.255.250", 1900))
        except OSError:
            pass


def ssdp():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    s.bind(("", 1900))
    s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                 struct.pack("4s4s", socket.inet_aton("239.255.255.250"), socket.inet_aton(IP_MAC)))
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(IP_MAC))
    validos = {"ssdp:all", "upnp:rootdevice", UDN, TIPO, *SERVICIOS.values()}
    ultimo = 0
    s.settimeout(5)
    while True:
        if time.time() - ultimo > 60:
            ssdp_anuncios(s)
            ultimo = time.time()
        try:
            datos, origen = s.recvfrom(4096)
        except socket.timeout:
            continue
        texto = datos.decode(errors="replace")
        if not texto.startswith("M-SEARCH"):
            continue
        m = re.search(r"^ST:\s*(.+?)\s*$", texto, re.M | re.I)
        if os.environ.get("DEPURAR"):
            registro(f"M-SEARCH de {origen}: {m.group(1) if m else '?'}")
        if not m or m.group(1) not in validos:
            continue
        st = TIPO if m.group(1) == "ssdp:all" else m.group(1)
        r = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        r.sendto(ssdp_respuesta(st), origen)
        r.close()


def avisar_a_stremio():
    """Stremio busca teles solo al arrancar y no oye la multidifusión de la propia Mac:
    cada vez que aparece un servidor de Stremio nuevo, se le responde directo a su socket SSDP."""
    import subprocess
    avisados = set()
    while True:
        try:
            pids = subprocess.run(["pgrep", "-f", "Stremio.app/Contents/MacOS/server.js"],
                                  capture_output=True, text=True).stdout.split()
            for pid in pids:
                salida = subprocess.run(["lsof", "-nP", "-a", "-p", pid, "-iUDP"],
                                        capture_output=True, text=True).stdout
                for ip, puerto in re.findall(r"UDP (\d+\.\d+\.\d+\.\d+):(\d+)", salida):
                    if puerto in ("5353", "1900") or (pid, ip, puerto) in avisados:
                        continue
                    r = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    r.sendto(ssdp_respuesta(TIPO), (ip, int(puerto)))
                    r.close()
                    avisados.add((pid, ip, puerto))
                    registro(f"avisado a Stremio (pid {pid}, {ip}:{puerto})")
        except Exception as e:
            registro(f"aviso a Stremio falló: {e!r}")
        time.sleep(5)


def main():
    global ROKU, IP_MAC
    while True:
        try:
            ROKU = E.buscar_roku()
            IP_MAC = E.ip_mac(ROKU)
            break
        except (SystemExit, Exception) as e:
            registro(f"{e}; reintento en 30 s")
            time.sleep(30)
    global CONV
    CONV = H.Conversor()
    servidor = ThreadingHTTPServer(("0.0.0.0", PUERTO), Manejador)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    threading.Thread(target=vigilante, daemon=True).start()
    threading.Thread(target=avisar_a_stremio, daemon=True).start()
    try:
        import control_tele
        control_tele.arrancar()
    except Exception as e:
        registro(f"control de la tele sin arrancar: {e}")
    registro(f"«{NOMBRE}» escuchando en http://{IP_MAC}:{PUERTO} → Roku {ROKU}")
    ssdp()


if __name__ == "__main__":
    main()
