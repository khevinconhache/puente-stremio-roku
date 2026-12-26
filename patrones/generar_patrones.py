"""Genera los patrones de calibración del canal Puente.

Cada patrón se dibuja directamente en códigos Y de video (rango limitado BT.709,
negro = 16, blanco = 235) para que llegue a la tele sin conversiones intermedias.
Salen dos versiones por patrón:
  canal/patrones/NN_nombre.mp4  1920x1080 H.264, para el plano de video (píxel por píxel)
  canal/patrones/NN_nombre.png  1280x720, respaldo para el plano gráfico
"""
import os, subprocess, sys

FFMPEG = "/Applications/Stremio.app/Contents/MacOS/ffmpeg"
FUENTE = "/System/Library/Fonts/Supplemental/Arial.ttf"
W, H = 1920, 1080
BASE = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(os.path.dirname(BASE), "canal", "patrones")
TMP = os.path.join(BASE, "tmp")


def lienzo(y=16):
    return [bytearray([y]) * W for _ in range(H)]


def caja(img, x0, y0, x1, y1, y):
    for f in range(max(0, y0), min(H, y1)):
        img[f][max(0, x0):min(W, x1)] = bytes([y]) * (min(W, x1) - max(0, x0))


def marco(img, x0, y0, x1, y1, grosor, y):
    caja(img, x0, y0, x1, y0 + grosor, y)
    caja(img, x0, y1 - grosor, x1, y1, y)
    caja(img, x0, y0, x0 + grosor, y1, y)
    caja(img, x1 - grosor, y0, x1, y1, y)


def textos(etiquetas):
    """Filtro drawtext con etiquetas [(texto, x, y, tamaño, código Y)]."""
    partes = []
    for t, x, y, tam, cod in etiquetas:
        g = round((cod - 16) * 255 / 219)
        color = f"0x{g:02x}{g:02x}{g:02x}"
        t = t.replace(":", r"\:").replace("'", "")
        partes.append(f"drawtext=fontfile={FUENTE}:text='{t}':x={x}:y={y}:fontsize={tam}:fontcolor={color}")
    return ",".join(partes)


def negro():
    img = lienzo(16)
    codigos = [8, 12, 20, 24, 32]
    ancho, sep = 170, 70
    total = len(codigos) * ancho + (len(codigos) - 1) * sep
    x = (W - total) // 2
    etiquetas = []
    for i, c in enumerate(codigos):
        caja(img, x, 200, x + ancho, 820, c)
        etiquetas.append((str(i + 1), x + ancho // 2 - 12, 850, 44, 60))
        x += ancho + sep
    return img, etiquetas


def blanco():
    img = lienzo(16)
    codigos = [215, 222, 229, 235, 242, 249, 254]
    ancho = 200
    x = (W - ancho * len(codigos)) // 2
    etiquetas = []
    for i, c in enumerate(codigos):
        caja(img, x, 220, x + ancho, 800, c)
        etiquetas.append((str(i + 1), x + ancho // 2 - 12, 830, 44, 140))
        x += ancho
    return img, etiquetas


def grises():
    img = lienzo(16)
    for col in range(W):
        img[0][col] = 16 + round(219 * col / (W - 1))
    for f in range(80, 500):
        img[f][:] = img[0]
    caja(img, 0, 0, W, 80, 16)
    pasos = 20
    for i in range(pasos):
        x0, x1 = i * W // pasos, (i + 1) * W // pasos
        caja(img, x0, 580, x1, 1000, 16 + round(219 * i / (pasos - 1)))
    return img, []


def nitidez():
    img = lienzo(126)
    # bloques de líneas de 1 y 2 píxeles, verticales y horizontales
    def rayas(x0, y0, w, h, paso, vertical):
        for f in range(y0, y0 + h):
            for c in range(x0, x0 + w):
                k = (c - x0) if vertical else (f - y0)
                img[f][c] = 235 if (k // paso) % 2 == 0 else 16
    rayas(200, 160, 360, 300, 1, True)
    rayas(620, 160, 360, 300, 1, False)
    rayas(1040, 160, 360, 300, 2, True)
    rayas(1460, 160, 260, 300, 2, False)
    # líneas gruesas negras sobre gris, donde se ve el halo del realce
    caja(img, 200, 600, 1720, 606, 16)
    caja(img, 956, 520, 964, 980, 16)
    marco(img, 300, 680, 820, 940, 4, 16)
    marco(img, 1100, 680, 1620, 940, 4, 235)
    return img, [("1 px", 200, 470, 34, 60), ("1 px", 620, 470, 34, 60),
                 ("2 px", 1040, 470, 34, 60), ("2 px", 1460, 470, 34, 60)]


def bordes():
    img = lienzo(16)
    marco(img, 0, 0, W, H, 1, 235)
    for pct, cod in ((0.025, 160), (0.05, 100)):
        dx, dy = round(W * pct), round(H * pct)
        marco(img, dx, dy, W - dx, H - dy, 2, cod)
    caja(img, W // 2 - 1, 0, W // 2 + 1, H, 60)
    caja(img, 0, H // 2 - 1, W, H // 2 + 1, 60)
    return img, [("2,5", 70, 70, 30, 160), ("5", 120, 118, 30, 100)]


PATRONES = [
    ("01_negro", negro),
    ("02_blanco", blanco),
    ("03_grises", grises),
    ("04_color", None),
    ("05_nitidez", nitidez),
    ("06_bordes", bordes),
]

COMUN = ["-c:v", "libx264", "-preset", "slow", "-tune", "stillimage", "-crf", "6",
         "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p", "-g", "96",
         "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709",
         "-color_trc", "bt709", "-movflags", "+faststart", "-an"]


def main():
    os.makedirs(SALIDA, exist_ok=True)
    os.makedirs(TMP, exist_ok=True)
    for nombre, fn in PATRONES:
        mp4 = os.path.join(SALIDA, nombre + ".mp4")
        png = os.path.join(SALIDA, nombre + ".png")
        if fn is None:
            entrada = ["-f", "lavfi", "-i", "smptehdbars=s=1920x1080:r=24:d=4"]
            vf = []
        else:
            img, etiquetas = fn()
            yuv = os.path.join(TMP, nombre + ".yuv")
            with open(yuv, "wb") as f:
                for fila in img:
                    f.write(fila)
                f.write(bytes([128]) * (W * H // 2))      # croma neutro
            entrada = ["-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", "24",
                       "-color_range", "tv", "-stream_loop", "95", "-i", yuv]
            vf = ["-vf", textos(etiquetas)] if etiquetas else []
        subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *entrada, *vf,
                        "-t", "4", *COMUN, mp4], check=True)
        subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", mp4, "-frames:v", "1",
                        "-vf", "scale=1280:720:flags=lanczos:in_range=tv:out_range=pc,format=rgb24", png],
                       check=True)
        print(nombre, os.path.getsize(mp4) // 1024, "KB mp4,", os.path.getsize(png) // 1024, "KB png")
    for x in os.listdir(TMP):
        os.remove(os.path.join(TMP, x))


if __name__ == "__main__":
    sys.exit(main())
