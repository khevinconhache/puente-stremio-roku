"""Conversor HLS propio para la Roku TV.

Arma una lista VOD completa (segmentos de 4 s numerados desde el inicio) y
produce los segmentos con el ffmpeg de Stremio y VideoToolbox a medida que la
tele los pide. Si la tele salta lejos, reinicia ffmpeg en ese punto con las
marcas de tiempo alineadas. Borra lo ya visto para no llenar el disco y frena
ffmpeg cuando va demasiado adelantado.

Modos de imagen:
  ajustar  la imagen entera, con barras si hace falta
  llenar   llena la pantalla recortando los bordes
  estirar  llena la pantalla deformando la imagen
"""
import hashlib, json, math, os, re, shutil, signal, subprocess, threading, time

FFMPEG = "/Applications/Stremio.app/Contents/MacOS/ffmpeg"
FFPROBE = "/Applications/Stremio.app/Contents/MacOS/ffprobe"
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache")
SEG = 4                 # segundos por segmento
ADELANTO_MAX = 75       # segmentos que ffmpeg puede ir por delante (5 min)
CONSERVAR_ATRAS = 30    # segmentos ya vistos que se guardan (2 min)
MODOS = ("ajustar", "llenar", "estirar")
FILTROS = {
    "ajustar": "scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1",
    "llenar": "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1",
    "estirar": "scale=1920:1080,setsar=1",
}


def registro(msg):
    print(time.strftime("%H:%M:%S"), "[hls]", msg, flush=True)


def sondear(url):
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries",
                        "format=duration:stream=index,codec_type,codec_name,channels:stream_tags=language",
                        "-of", "json", url], capture_output=True, text=True, timeout=120)
    return json.loads(r.stdout or "{}")


class Sesion:
    def __init__(self, fuente, modo, info):
        self.fuente, self.modo = fuente, modo
        self.id = hashlib.sha1(f"{fuente}|{modo}".encode()).hexdigest()[:12]
        self.dir = os.path.join(CACHE, self.id)
        os.makedirs(self.dir, exist_ok=True)
        self.duracion = float(info.get("format", {}).get("duration") or 0) or 3 * 3600
        self.total = math.ceil(self.duracion / SEG)
        audios = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
        spa = [s for s in audios if (s.get("tags") or {}).get("language", "").lower() in ("spa", "es", "esp")]
        self.audio = (spa or audios or [None])[0]
        self.proc, self.inicio_proc = None, 0
        self.ultimo_pedido, self.pausado, self.toque = 0, False, time.time()
        self.lock = threading.Lock()

    # ---- lista ----
    def lista(self):
        lineas = ["#EXTM3U", "#EXT-X-VERSION:3", f"#EXT-X-TARGETDURATION:{SEG}",
                  "#EXT-X-MEDIA-SEQUENCE:0", "#EXT-X-PLAYLIST-TYPE:VOD"]
        for n in range(self.total):
            d = min(SEG, self.duracion - n * SEG)
            lineas += [f"#EXTINF:{d:.3f},", f"seg{n:05d}.ts"]
        lineas.append("#EXT-X-ENDLIST")
        return "\n".join(lineas) + "\n"

    # ---- ffmpeg ----
    def producidos(self):
        """Segmentos terminados según la lista que escribe ffmpeg."""
        try:
            with open(os.path.join(self.dir, f"ff_{self.inicio_proc}.m3u8")) as f:
                nums = [int(x) for x in re.findall(r"seg(\d{5})\.ts", f.read())]
            return max(nums) if nums else self.inicio_proc - 1
        except FileNotFoundError:
            return self.inicio_proc - 1

    def arrancar(self, n):
        self.detener()
        os.makedirs(self.dir, exist_ok=True)
        self.inicio_proc = n
        t = n * SEG
        cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin"]
        if t:
            cmd += ["-ss", str(t)]
        cmd += ["-i", self.fuente, "-map", "0:v:0"]
        if self.audio is not None:
            cmd += ["-map", f"0:{self.audio['index']}"]
        cmd += ["-vf", FILTROS[self.modo] + ",format=yuv420p",
                "-c:v", "h264_videotoolbox", "-profile:v", "high", "-level", "4.1",
                "-b:v", "5M", "-maxrate", "7M", "-bufsize", "10M", "-allow_sw", "1",
                "-force_key_frames", f"expr:gte(t,n_forced*{SEG})",
                "-c:a", "aac", "-ac", "2", "-b:a", "192k", "-ar", "48000",
                "-output_ts_offset", str(t), "-muxdelay", "0",
                "-f", "hls", "-hls_time", str(SEG), "-hls_list_size", "0",
                "-hls_playlist_type", "event", "-hls_segment_type", "mpegts",
                "-start_number", str(n), "-hls_flags", "independent_segments+temp_file",
                "-hls_segment_filename", os.path.join(self.dir, "seg%05d.ts"),
                os.path.join(self.dir, f"ff_{n}.m3u8")]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=open(os.path.join(self.dir, "ffmpeg.log"), "a"))
        self.pausado = False
        registro(f"{self.id} ({self.modo}) ffmpeg desde segmento {n} ({t} s)")

    def detener(self):
        if self.proc and self.proc.poll() is None:
            if self.pausado:
                self.proc.send_signal(signal.SIGCONT)
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc, self.pausado = None, False

    def segmento(self, n, espera=60):
        """Devuelve la ruta del segmento n, produciéndolo si hace falta.
        Con temp_file, ffmpeg escribe .tmp y renombra al terminar: si el .ts existe, está completo."""
        ruta = os.path.join(self.dir, f"seg{n:05d}.ts")
        with self.lock:
            self.ultimo_pedido, self.toque = n, time.time()
            if not os.path.exists(ruta):
                vivo = self.proc is not None and self.proc.poll() is None
                if not vivo or n < self.inicio_proc or n > self.producidos() + 4:
                    self.arrancar(n)
                elif self.pausado:
                    self.proc.send_signal(signal.SIGCONT)
                    self.pausado = False
        limite = time.time() + espera
        while time.time() < limite:
            if os.path.exists(ruta):
                return ruta
            with self.lock:
                if self.proc is None or self.proc.poll() is not None:
                    if self.proc is not None and self.proc.returncode != 0:
                        registro(f"{self.id} ffmpeg terminó con {self.proc.returncode}; reintento")
                    self.arrancar(n)
            time.sleep(0.2)
        return None

    def mantener(self):
        """Borra lo ya visto y frena ffmpeg si va muy adelante."""
        with self.lock:
            for nombre in os.listdir(self.dir):
                m = re.match(r"seg(\d{5})\.ts$", nombre)
                if m and int(m.group(1)) < self.ultimo_pedido - CONSERVAR_ATRAS:
                    try:
                        os.remove(os.path.join(self.dir, nombre))
                    except OSError:
                        pass
            if self.proc and self.proc.poll() is None:
                adelanto = self.producidos() - self.ultimo_pedido
                if adelanto > ADELANTO_MAX and not self.pausado:
                    self.proc.send_signal(signal.SIGSTOP)
                    self.pausado = True
                elif adelanto < ADELANTO_MAX - 15 and self.pausado:
                    self.proc.send_signal(signal.SIGCONT)
                    self.pausado = False

    def cerrar(self):
        with self.lock:
            self.detener()
        shutil.rmtree(self.dir, ignore_errors=True)


class Conversor:
    def __init__(self):
        self.sesiones = {}
        self.fuentes = {}     # id -> (fuente, info)
        self.lock = threading.Lock()
        os.makedirs(CACHE, exist_ok=True)
        self.registro = os.path.join(CACHE, "fuentes.json")
        for nombre in os.listdir(CACHE):          # segmentos viejos fuera; el registro de fuentes se queda
            ruta = os.path.join(CACHE, nombre)
            if os.path.isdir(ruta):
                shutil.rmtree(ruta, ignore_errors=True)
        try:
            with open(self.registro) as f:
                self.fuentes = {k: tuple(v) for k, v in json.load(f).items()}
        except Exception:
            self.fuentes = {}
        threading.Thread(target=self._limpieza, daemon=True).start()

    def preparar(self, fuente, info=None):
        """Registra una fuente y devuelve su identificador corto."""
        fid = hashlib.sha1(fuente.encode()).hexdigest()[:10]
        with self.lock:
            if fid not in self.fuentes:
                self.fuentes[fid] = (fuente, info or sondear(fuente))
                recientes = dict(list(self.fuentes.items())[-30:])
                with open(self.registro, "w") as f:
                    json.dump(recientes, f)
        return fid

    def sesion(self, fid, modo):
        if modo not in MODOS or fid not in self.fuentes:
            return None
        with self.lock:
            clave = (fid, modo)
            if clave not in self.sesiones:
                # una sola conversión viva por fuente: al cambiar de modo se cierra la anterior
                for otra in [k for k in self.sesiones if k[0] == fid]:
                    self.sesiones.pop(otra).cerrar()
                fuente, info = self.fuentes[fid]
                self.sesiones[clave] = Sesion(fuente, modo, info)
            return self.sesiones[clave]

    def cerrar_todo_menos(self, fid):
        with self.lock:
            for k in [k for k in self.sesiones if k[0] != fid]:
                self.sesiones.pop(k).cerrar()

    def _limpieza(self):
        while True:
            time.sleep(5)
            with self.lock:
                sesiones = list(self.sesiones.items())
            for clave, s in sesiones:
                s.mantener()
                if time.time() - s.toque > 20 * 60:   # 20 min sin pedidos: se cierra
                    with self.lock:
                        self.sesiones.pop(clave, None)
                    s.cerrar()
                    registro(f"{s.id} cerrada por inactividad")
