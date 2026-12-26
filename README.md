# Puente Stremio para Roku TV

Manda a una Roku TV lo que está sonando en Stremio en la Mac, y de paso la controla. La tele aparece en el botón de transmitir de Stremio como «Tele Roku».

## Qué hace

- **Se anuncia como televisor DLNA** para que Stremio lo encuentre, y traduce pausa, reanudar, detener y adelantar.
- **Convierte solo cuando hace falta.** Si la tele no reproduce el formato, lo pasa a H.264 1080p en vivo con el acelerador de video de la Mac. Se puede ajustar, llenar o estirar la imagen.
- **Canal propio para Roku** con subtítulos, patrones de calibración y ficha técnica.
- **Escenas por red local:** `http://<tu-mac>:8792/escena/netflix`, `/temporizador/30`, `/youtube?v=…`, `/estado`.
- **Atajos** de un toque para la Mac y para el iPhone.

## Qué necesita

- Una Mac con [Stremio](https://www.stremio.com) instalado (usa el ffmpeg que trae) y Python 3; no hay que instalar bibliotecas.
- Una Roku TV en el mismo Wi-Fi, con el **modo desarrollador** activado y «Control por apps móviles» en **Permisivo**.

## Instalación

1. Copiá `config.ejemplo.json` como `config.json` y poné la dirección de tu tele. Si cambia, el puente la vuelve a buscar.
2. Empaquetá el canal e instalalo en `http://<tu-tele>` con el usuario `rokudev`:

   ```bash
   cd canal && zip -qr -X ../PuenteStremio.zip manifest source components images patrones
   ```
3. Arrancá el receptor con `python3 receptor_dlna.py`. Para tener aplicaciones de un toque, corré `Atajos/crear_apps_mac.zsh`; para que arranque con la Mac, `instalar_inicio_automatico.zsh`.

## Cómo está hecho

| Pieza | Qué hace |
|---|---|
| `receptor_dlna.py` | Recibe la orden de Stremio y manda el video al canal |
| `conversor_hls.py` | Produce el video por segmentos a medida que la tele los pide |
| `control_tele.py` | Escucha los eventos de la tele y ofrece las escenas |
| `enviar_a_la_tele.py` | Envía a mano lo que suena en Stremio o un enlace |
| `canal/` | El canal de Roku, en BrightScript |
| `patrones/generar_patrones.py` | Dibuja los patrones de calibración |
| `pruebas_escenas.py` | Ejecuta cada escena y comprueba en la tele que se cumplió |

El control por red no pide contraseña: usalo solo en una red de confianza. Se probó con una Roku TV 1080p con Roku OS 16; otros modelos pueden numerar distinto las entradas. No trae contenido: reproduce lo que vos tengas en Stremio. No está afiliado a Stremio ni a Roku.

Hecho por Casa Sánchez Zamora con [Claude Code](https://claude.com/claude-code).
