#!/usr/bin/env python3
"""Control de una Roku TV: eventos en vivo, registro y escenas.

Corre dentro del receptor (que tiene el permiso de red local) o solo:
    python3 -I control_tele.py

Qué hace
  * Escucha la sesión de eventos ECP-2 de la tele (encendido, aplicación,
    entrada, volumen, reproducción) y guarda cada evento en
    registro/eventos_AAAA-MM-DD.jsonl.
  * Mantiene el estado actual de la tele.
  * Ofrece escenas por HTTP en el puerto 8792:
        GET /estado                    estado actual en JSON
        GET /escena/<nombre>           switch, stremio, netflix, youtube, prime,
                                       disney, hbo, spotify, tv, hdmi1, hdmi3,
                                       patrones, ficha, apagar, encender
        GET /youtube?v=<id o enlace>   abre ese video de YouTube
        GET /temporizador/<minutos>    apaga la tele en N minutos (0 lo cancela)
        GET /tecla/<Tecla>             cualquier tecla ECP (Info = ✱)
  * Si la tele cambia de dirección, la vuelve a encontrar por SSDP.
Solo biblioteca estándar.
"""
import base64, hashlib, json, os, re, socket, struct, sys, threading, time
import urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(BASE, "config.json")
REGISTRO = os.path.join(BASE, "registro")
PUERTO = 8792

APPS = {"netflix": "12", "youtube": "837", "prime": "13", "disney": "291097", "hbo": "61322",
        "spotify": "22297", "stremio": "dev", "puente": "dev",
        "switch": "tvinput.hdmi2", "hdmi1": "tvinput.hdmi1", "hdmi3": "tvinput.hdmi3", "tv": "tvinput.dtv"}

# Clave pública con la que la app oficial de Roku firma la sesión ECP-2
_CLAVE = "95E610D0-7C29-44EF-FB0F-97F1FCE4C297"
CLAVE = "".join(c if c == "-" else format((24 - int(c, 16)) & 15, "X") for c in _CLAVE)
EVENTOS = ("+power-mode-changed,+plugin-ui-run,+plugin-ui-exit,+plugin-ui-run-script,"
           "+media-player-state-changed,+volume-changed,+tvinput-ui-run,+tv-channel-changed,"
           "+screensaver-run,+screensaver-exit,+plugins-changed,+audio-setting-changed,"
           "+device-name-changed,+textedit-opened,+textedit-closed")


def log(msg):
    print(time.strftime("%H:%M:%S"), "[tele]", msg, flush=True)


# ---------------- dirección de la tele ----------------
def leer_config():
    try:
        with open(CONFIG) as f:
            return json.load(f)
    except Exception:
        return {}


def guardar_config(cfg):
    tmp = CONFIG + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, CONFIG)


def es_roku(ip):
    try:
        with urllib.request.urlopen(f"http://{ip}:8060/query/device-info", timeout=3) as r:
            return b"<device-info>" in r.read()
    except Exception:
        return False


def buscar_ssdp(espera=4):
    msg = (b'M-SEARCH * HTTP/1.1\r\nHost: 239.255.255.250:1900\r\n'
           b'Man: "ssdp:discover"\r\nST: roku:ecp\r\nMX: 3\r\n\r\n')
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.settimeout(espera)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    try:
        s.sendto(msg, ("239.255.255.250", 1900))
        while True:
            datos, _ = s.recvfrom(2048)
            m = re.search(rb"LOCATION:\s*http://([\d.]+):8060", datos, re.I)
            if m:
                return m.group(1).decode()
    except OSError:
        return None
    finally:
        s.close()


class Tele:
    def __init__(self):
        self.ip = leer_config().get("roku", "")
        self.estado = {"conectado": False, "encendida": None, "app": None, "app_id": None,
                       "volumen": None, "silencio": None, "reproduccion": None, "ultimo_evento": None}
        self.lock = threading.Lock()
        self.temporizador = None
        self.apagado_en = None

    # ---- red ----
    def asegurar_ip(self):
        if es_roku(self.ip):
            return self.ip
        nueva = buscar_ssdp()
        if nueva and nueva != self.ip and es_roku(nueva):
            log(f"la tele cambió de dirección: {self.ip} → {nueva}")
            self.ip = nueva
            cfg = leer_config()
            cfg["roku"] = nueva
            guardar_config(cfg)
        return self.ip

    def ecp(self, ruta, metodo="POST", espera=5):
        req = urllib.request.Request(f"http://{self.ip}:8060/{ruta}", data=b"" if metodo == "POST" else None,
                                     method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=espera) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, ""
        except OSError:
            self.asegurar_ip()
            with urllib.request.urlopen(urllib.request.Request(
                    f"http://{self.ip}:8060/{ruta}", data=b"" if metodo == "POST" else None, method=metodo),
                    timeout=espera) as r:
                return r.status, r.read().decode("utf-8", "replace")

    def consulta(self, que):
        return self.ecp(f"query/{que}", "GET")[1]

    def tecla(self, k):
        return self.ecp(f"keypress/{urllib.parse.quote(k)}")[0]

    def lanzar(self, app, **params):
        q = ("?" + urllib.parse.urlencode(params)) if params else ""
        return self.ecp(f"launch/{app}{q}")[0]

    # ---- estado leído directo de la tele ----
    def leer_estado(self):
        info = self.consulta("device-info")
        app = self.consulta("active-app")
        mp = self.consulta("media-player")
        pm = re.search(r"<power-mode>(\w+)</power-mode>", info)
        a = re.search(r'<app id="([^"]+)"[^>]*>([^<]*)</app>', app)
        st = re.search(r'<player[^>]*state="(\w+)"', mp)
        with self.lock:
            self.estado["encendida"] = (pm.group(1) == "PowerOn") if pm else None
            self.estado["app_id"], self.estado["app"] = (a.group(1), a.group(2)) if a else ("home", "Inicio")
            self.estado["reproduccion"] = st.group(1) if st else None
            return dict(self.estado)

    def encender(self):
        if self.leer_estado().get("encendida"):
            return True
        # justo después de apagarse la tele ignora el primer PowerOn: se repite cada 3 s
        for intento in range(10):
            if intento % 6 == 0:
                self.tecla("PowerOn")
            time.sleep(0.5)
            try:
                if self.leer_estado().get("encendida"):
                    time.sleep(1.5)        # deja terminar el arranque de la interfaz
                    return True
            except Exception:
                pass
        for _ in range(5):
            self.tecla("PowerOn")
            for _ in range(6):
                time.sleep(0.5)
                try:
                    if self.leer_estado().get("encendida"):
                        time.sleep(1.5)
                        return True
                except Exception:
                    pass
        return False

    # ---- escenas ----
    def escena(self, nombre):
        nombre = nombre.lower()
        if nombre == "apagar":
            self.tecla("PowerOff")
            return {"ok": True, "hecho": "apagada"}
        if nombre == "encender":
            return {"ok": self.encender(), "hecho": "encendida"}
        if nombre in ("patrones", "ficha"):
            self.encender()
            c = self.lanzar("dev", contentId=f"puente:{nombre}", mediaType="movie")
            return {"ok": c in (200, 204), "codigo": c}
        if nombre in APPS:
            self.encender()
            c = self.lanzar(APPS[nombre])
            return {"ok": c in (200, 204), "codigo": c, "app": APPS[nombre]}
        return {"ok": False, "error": f"escena desconocida: {nombre}"}

    def youtube(self, v):
        m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})", v) or \
            re.fullmatch(r"([A-Za-z0-9_-]{11})", v.strip())
        if not m:
            return {"ok": False, "error": "no encontré el identificador del video"}
        self.encender()
        c = self.lanzar("837", contentId=m.group(1), mediaType="live")
        return {"ok": c in (200, 204), "video": m.group(1)}

    def programar_apagado(self, minutos):
        if self.temporizador:
            self.temporizador.cancel()
            self.temporizador, self.apagado_en = None, None
        if minutos <= 0:
            log("temporizador cancelado")
            return {"ok": True, "temporizador": None}
        self.apagado_en = time.time() + minutos * 60

        def apagar():
            log("temporizador: apago la tele")
            self.tecla("PowerOff")
            self.temporizador, self.apagado_en = None, None
        self.temporizador = threading.Timer(minutos * 60, apagar)
        self.temporizador.daemon = True
        self.temporizador.start()
        log(f"temporizador: apagado en {minutos} min")
        return {"ok": True, "apaga_a_las": time.strftime("%H:%M", time.localtime(self.apagado_en))}

    # ---------------- sesión de eventos ECP-2 ----------------
    def _ws(self):
        s = socket.create_connection((self.ip, 8060), 6)
        clave = base64.b64encode(os.urandom(16)).decode()
        s.sendall((f"GET /ecp-session HTTP/1.1\r\nHost: {self.ip}:8060\r\nUpgrade: websocket\r\n"
                   f"Connection: Upgrade\r\nSec-WebSocket-Key: {clave}\r\nSec-WebSocket-Version: 13\r\n"
                   f"Sec-WebSocket-Protocol: ecp-2\r\n\r\n").encode())
        cab = b""
        while b"\r\n\r\n" not in cab:
            b = s.recv(1)
            if not b:
                raise ConnectionError("la tele cerró la conexión")
            cab += b
        if b" 101 " not in cab.split(b"\r\n")[0]:
            raise ConnectionError(cab.split(b"\r\n")[0].decode())
        return s

    @staticmethod
    def _recibir(s, n):
        d = b""
        while len(d) < n:
            b = s.recv(n - len(d))
            if not b:
                raise ConnectionError("la tele cerró la conexión")
            d += b
        return d

    def _leer(self, s):
        b0, b1 = self._recibir(s, 2)
        n = b1 & 127
        if n == 126:
            n = struct.unpack(">H", self._recibir(s, 2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self._recibir(s, 8))[0]
        datos = self._recibir(s, n)
        op = b0 & 15
        if op == 9:                       # ping → pong
            self._enviar(s, datos, 10)
            return None
        if op == 8:
            raise ConnectionError("cierre de sesión")
        return datos

    @staticmethod
    def _enviar(s, datos, op=1):
        if isinstance(datos, dict):
            datos = json.dumps(datos).encode()
        m = os.urandom(4)
        n = len(datos)
        cab = bytes([0x80 | op]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n))
        s.sendall(cab + m + bytes(b ^ m[i % 4] for i, b in enumerate(datos)))

    def escuchar(self):
        espera = 2
        while True:
            try:
                self.asegurar_ip()
                s = self._ws()
                s.settimeout(90)
                reto = json.loads(self._leer(s))["param-challenge"]
                firma = base64.b64encode(hashlib.sha1((reto + CLAVE).encode()).digest()).decode()
                self._enviar(s, {"request": "authenticate", "request-id": "1", "param-response": firma})
                if json.loads(self._leer(s)).get("status") != "200":
                    raise ConnectionError("la tele rechazó la autenticación")
                self._enviar(s, {"request": "request-events", "request-id": "2", "param-events": EVENTOS})
                self.estado["conectado"] = True
                log(f"escuchando eventos de la tele en {self.ip}")
                try:
                    self.leer_estado()
                except Exception:
                    pass
                espera = 2
                ultimo = time.time()
                while True:
                    try:
                        datos = self._leer(s)
                    except socket.timeout:
                        # sin novedades: un ping propio mantiene viva la sesión
                        self._enviar(s, b"vivo", 9)
                        continue
                    if datos:
                        self._evento(json.loads(datos))
                    if time.time() - ultimo > 600:
                        ultimo = time.time()
            except Exception as e:
                self.estado["conectado"] = False
                log(f"sesión de eventos caída ({e}); reintento en {espera} s")
                time.sleep(espera)
                espera = min(espera * 2, 60)

    def _evento(self, ev):
        tipo = ev.get("notify")
        if not tipo:
            return
        with self.lock:
            self.estado["ultimo_evento"] = tipo
            if tipo == "volume-changed":
                self.estado["volumen"] = int(ev.get("param-volume", 0))
                self.estado["silencio"] = ev.get("param-mute") == "true"
            elif tipo == "power-mode-changed":
                self.estado["encendida"] = ev.get("param-power-mode") == "power-on" or \
                    ev.get("param-power-mode", "").lower() in ("poweron", "power-on")
            elif tipo in ("plugin-ui-run", "tvinput-ui-run"):
                ids = [v for k, v in ev.items() if k.startswith("param-") and k.endswith("-id")]
                self.estado["app_id"] = ids[0] if ids else self.estado["app_id"]
                self.estado["app"] = ev.get("param-channel-title") or ev.get("param-tvinput-name") or self.estado["app_id"]
            elif tipo == "media-player-state-changed":
                self.estado["reproduccion"] = ev.get("param-media-player-state")
        os.makedirs(REGISTRO, exist_ok=True)
        ev = {"hora": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **ev}
        with open(os.path.join(REGISTRO, time.strftime("eventos_%Y-%m-%d.jsonl")), "a") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")


TELE = Tele()


class Manejador(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, codigo=200):
        d = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(d)))
        self.end_headers()
        self.wfile.write(d)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        partes = [p for p in u.path.split("/") if p]
        q = urllib.parse.parse_qs(u.query)
        try:
            if partes == ["estado"]:
                e = TELE.leer_estado()
                if TELE.apagado_en:
                    e["apaga_a_las"] = time.strftime("%H:%M", time.localtime(TELE.apagado_en))
                return self._json(e)
            if len(partes) == 2 and partes[0] == "escena":
                return self._json(TELE.escena(partes[1]))
            if partes == ["youtube"]:
                return self._json(TELE.youtube(q.get("v", [""])[0]))
            if len(partes) == 2 and partes[0] == "temporizador":
                return self._json(TELE.programar_apagado(int(partes[1])))
            if len(partes) == 2 and partes[0] == "tecla":
                return self._json({"ok": TELE.tecla(partes[1]) in (200, 204)})
            return self._json({"error": "ruta desconocida"}, 404)
        except Exception as e:
            return self._json({"ok": False, "error": str(e)}, 500)

    do_POST = do_GET


def arrancar():
    """Arranca el servidor de escenas y la escucha de eventos en hilos."""
    srv = ThreadingHTTPServer(("0.0.0.0", PUERTO), Manejador)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=TELE.escuchar, daemon=True).start()
    log(f"escenas en http://0.0.0.0:{PUERTO}")
    return srv


if __name__ == "__main__":
    arrancar()
    while True:
        time.sleep(3600)
