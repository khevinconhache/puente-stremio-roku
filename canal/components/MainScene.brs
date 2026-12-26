' ---------- arranque ----------
sub init()
    m.video = m.top.findNode("video")
    m.estado = m.top.findNode("estado")
    m.video.observeField("state", "alCambiarEstado")

    m.aviso = m.top.findNode("aviso")
    m.avisoTexto = m.top.findNode("avisoTexto")
    m.avisoReloj = m.top.findNode("avisoReloj")
    m.avisoReloj.observeField("fire", "ocultarAviso")

    m.capa = m.top.findNode("capaSubs")
    m.relojSubs = m.top.findNode("relojSubs")
    m.relojSubs.observeField("fire", "alPasarTiempo")

    m.menu = m.top.findNode("menu")
    m.menuFilas = m.top.findNode("menuFilas")
    m.menuMarca = m.top.findNode("menuMarca")
    m.menuAbierto = false
    m.fila = 0

    m.modos = ["ajustar", "llenar", "estirar"]
    m.nombresModo = { ajustar: "Ajustar", llenar: "Llenar pantalla", estirar: "Estirar" }

    ' opciones de subtítulos (se recuerdan)
    m.tamanos = [{ n: "Pequeño", v: 30 }, { n: "Mediano", v: 36 }, { n: "Grande", v: 44 }, { n: "Muy grande", v: 52 }]
    m.estilos = [{ n: "Contorno", v: "contorno" }, { n: "Sombra", v: "sombra" }, { n: "Caja", v: "caja" }, { n: "Caja sólida", v: "solida" }]
    m.colores = [{ n: "Blanco", v: "0xFFFFFFFF" }, { n: "Amarillo", v: "0xFFE14DFF" }, { n: "Gris claro", v: "0xD9D9D9FF" }]
    m.posiciones = [{ n: "Abajo", v: 676 }, { n: "Un poco más arriba", v: 620 }, { n: "Más arriba", v: 560 }]
    m.reg = CreateObject("roRegistrySection", "puente")
    m.op = {
        mostrar: leerNum("mostrar", 1),
        tamano: leerNum("tamano", 2),
        estilo: leerNum("estilo", 0),
        color: leerNum("color", 0),
        posicion: leerNum("posicion", 0),
        desfase: leerNum("desfase", 0)
    }

    m.cues = []
    m.ci = -1
    m.subs = ""
    m.lineasDibujadas = []
    initUtilidades()
    m.top.setFocus(true)
end sub

function leerNum(clave as String, defecto as Integer) as Integer
    v = m.reg.Read(clave)
    if v = "" then return defecto
    return Int(Val(v))
end function

sub guardarOpciones()
    for each k in m.op
        m.reg.Write(k, m.op[k].ToStr())
    end for
    m.reg.Flush()
end sub

function texto(aa as Object, clave as String) as String
    v = aa.Lookup(clave)
    if v = invalid then return ""
    return v.ToStr()
end function

' ---------- llegada de un video ----------
sub alPedir()
    p = m.top.pedido
    if p = invalid then return
    url = texto(p, "contentId")
    if url = "" then return
    if pedidoInterno(url) then return
    cerrarUtilidades()
    m.vista = "video"

    c = CreateObject("roSGNode", "ContentNode")
    c.url = url
    titulo = texto(p, "titulo")
    if titulo = "" then titulo = "Stremio"
    c.title = titulo
    formato = texto(p, "formato")
    if formato = "" then
        u = LCase(url)
        if Instr(1, u, ".m3u8") > 0 then
            formato = "hls"
        else if Instr(1, u, ".mkv") > 0 then
            formato = "mkv"
        else
            formato = "mp4"
        end if
    end if
    c.streamFormat = formato
    desde = texto(p, "desde")
    if desde <> "" then c.PlayStart = Val(desde)

    m.video.control = "stop"
    m.video.content = c
    m.estado.text = "Cargando " + titulo + "…"
    m.video.visible = true
    m.video.setFocus(true)
    m.video.control = "play"

    cargarSubtitulos(texto(p, "subs"))
    if m.subs <> "" then
        mostrarAviso("▼ subtítulos e imagen")
    else
        mostrarAviso("▲ imagen · ▼ ajustes")
    end if
end sub

sub cargarSubtitulos(url as String)
    if url = m.subs and m.cues.Count() > 0 then return
    m.subs = url
    m.cues = []
    m.ci = -1
    dibujar("")
    if url = "" then
        m.relojSubs.control = "stop"
        return
    end if
    m.tarea = CreateObject("roSGNode", "SubsTask")
    m.tarea.observeField("cues", "alCargarSubs")
    m.tarea.url = url
    m.tarea.control = "run"
end sub

sub alCargarSubs()
    m.cues = m.tarea.cues
    m.ci = -1
    if m.cues.Count() = 0 then
        mostrarAviso("No se pudieron leer los subtítulos")
    else
        m.relojSubs.control = "start"
    end if
end sub

' ---------- dibujo de subtítulos ----------
sub alPasarTiempo()
    if m.cues.Count() = 0 or m.op.mostrar = 0 or not m.video.visible then
        if m.ci <> -1 then
            m.ci = -1
            dibujar("")
        end if
        return
    end if
    t = m.video.position - m.op.desfase / 1000.0
    n = m.cues.Count()
    i = -1
    ' búsqueda binaria del último cue que empezó
    bajo = 0
    alto = n - 1
    while bajo <= alto
        medio = Int((bajo + alto) / 2)
        if m.cues[medio].s <= t then
            i = medio
            bajo = medio + 1
        else
            alto = medio - 1
        end if
    end while
    if i >= 0 and t >= m.cues[i].e then i = -1
    if i <> m.ci then
        m.ci = i
        if i = -1 then dibujar("") else dibujar(m.cues[i].t)
    end if
end sub

function nuevaEtiqueta(fuente as Object, color as String) as Object
    l = CreateObject("roSGNode", "SimpleLabel")
    l.fontUri = "font:BoldSystemFontFile"
    l.fontSize = fuente
    l.color = color
    return l
end function

function partirLinea(linea as String, tam as Integer) as Object
    ' parte en dos una línea demasiado ancha, en el espacio más cercano al centro
    prueba = nuevaEtiqueta(tam, "0xFFFFFFFF")
    prueba.text = linea
    if prueba.boundingRect().width <= 1160 then return [linea]
    centro = Int(Len(linea) / 2)
    mejor = -1
    for k = 1 to Len(linea)
        if Mid(linea, k, 1) = " " then
            if mejor = -1 or Abs(k - centro) < Abs(mejor - centro) then mejor = k
        end if
    end for
    if mejor = -1 then return [linea]
    return [Left(linea, mejor - 1), Mid(linea, mejor + 1)]
end function

sub dibujar(t as String)
    m.capa.removeChildrenIndex(m.capa.getChildCount(), 0)
    if t = "" then return
    tam = m.tamanos[m.op.tamano].v
    estilo = m.estilos[m.op.estilo].v
    color = m.colores[m.op.color].v
    base = m.posiciones[m.op.posicion].v
    alto = Int(tam * 1.28)

    lineas = []
    for each l in t.Split(Chr(10))
        for each parte in partirLinea(l, tam)
            lineas.Push(parte)
        end for
    end for

    total = lineas.Count()
    for idx = 0 to total - 1
        y = base - (total - idx) * alto
        principal = nuevaEtiqueta(tam, color)
        principal.text = lineas[idx]
        ancho = principal.boundingRect().width
        x = Int((1280 - ancho) / 2)

        if estilo = "caja" or estilo = "solida" then
            caja = CreateObject("roSGNode", "Rectangle")
            if estilo = "caja" then caja.color = "0x000000A6" else caja.color = "0x000000FF"
            caja.width = ancho + 24
            caja.height = alto
            caja.translation = [x - 12, y - Int(alto * 0.1)]
            m.capa.appendChild(caja)
        else if estilo = "contorno" then
            g = Int(tam / 16) + 1
            for each d in [[-g, 0], [g, 0], [0, -g], [0, g], [-g, -g], [g, g], [-g, g], [g, -g]]
                s = nuevaEtiqueta(tam, "0x000000FF")
                s.text = lineas[idx]
                s.translation = [x + d[0], y + d[1]]
                m.capa.appendChild(s)
            end for
        else if estilo = "sombra" then
            g = Int(tam / 12) + 1
            s = nuevaEtiqueta(tam, "0x000000D0")
            s.text = lineas[idx]
            s.translation = [x + g, y + g]
            m.capa.appendChild(s)
        end if
        principal.translation = [x, y]
        m.capa.appendChild(principal)
    end for
end sub

sub redibujar()
    if m.ci >= 0 and m.ci < m.cues.Count() then dibujar(m.cues[m.ci].t) else dibujar("Así se verán los subtítulos")
end sub

' ---------- aviso ----------
sub mostrarAviso(t as String)
    m.avisoTexto.text = t
    m.aviso.visible = true
    m.avisoReloj.control = "stop"
    m.avisoReloj.control = "start"
end sub

sub ocultarAviso()
    m.aviso.visible = false
end sub

' ---------- modo de imagen ----------
function modoActual() as String
    c = m.video.content
    if c = invalid then return ""
    r = CreateObject("roRegex", "/hls/[0-9a-f]+/(ajustar|llenar|estirar)/", "")
    partes = r.Match(c.url)
    if partes.Count() < 2 then return ""
    return partes[1]
end function

sub ponerModo(modo as String)
    c = m.video.content
    actual = modoActual()
    if actual = "" then
        mostrarAviso("Este video no permite cambiar la imagen")
        return
    end if
    if actual = modo then return
    r = CreateObject("roRegex", "/hls/([0-9a-f]+)/(ajustar|llenar|estirar)/", "")
    partes = r.Match(c.url)
    nuevo = CreateObject("roSGNode", "ContentNode")
    nuevo.url = r.Replace(c.url, "/hls/" + partes[1] + "/" + modo + "/")
    nuevo.title = c.title
    nuevo.streamFormat = c.streamFormat
    nuevo.PlayStart = m.video.position
    m.video.control = "stop"
    m.video.content = nuevo
    m.video.control = "play"
    mostrarAviso("Imagen: " + m.nombresModo[modo])
end sub

sub siguienteModo()
    actual = modoActual()
    siguiente = "ajustar"
    for i = 0 to m.modos.Count() - 1
        if m.modos[i] = actual then siguiente = m.modos[(i + 1) mod m.modos.Count()]
    end for
    ponerModo(siguiente)
end sub

' ---------- menú ----------
function filasMenu() as Object
    d = m.op.desfase / 1000.0
    signo = ""
    if d > 0 then signo = "+"
    desf = signo + Str(d).Trim() + " s"
    if m.op.desfase = 0 then desf = "en sincronía"
    modo = modoActual()
    if modo = "" then modo = "—" else modo = m.nombresModo[modo]
    if m.op.mostrar = 1 then mostrar = "Sí" else mostrar = "No"
    if m.subs = "" then mostrar = "No hay (elígelos en Stremio)"
    return [
        { n: "Subtítulos", v: mostrar },
        { n: "Tamaño", v: m.tamanos[m.op.tamano].n },
        { n: "Estilo", v: m.estilos[m.op.estilo].n },
        { n: "Color", v: m.colores[m.op.color].n },
        { n: "Posición", v: m.posiciones[m.op.posicion].n },
        { n: "Retraso", v: desf },
        { n: "Imagen", v: modo }
    ]
end function

sub pintarMenu()
    m.menuFilas.removeChildrenIndex(m.menuFilas.getChildCount(), 0)
    filas = filasMenu()
    for i = 0 to filas.Count() - 1
        a = CreateObject("roSGNode", "Label")
        a.font = "font:SmallSystemFont"
        a.color = "0xA8A8B3FF"
        a.text = filas[i].n
        a.translation = [0, i * 44 + 8]
        b = CreateObject("roSGNode", "Label")
        b.font = "font:SmallBoldSystemFont"
        b.color = "0xF2EFE8FF"
        b.width = 250
        b.horizAlign = "right"
        b.text = filas[i].v
        b.translation = [122, i * 44 + 8]
        m.menuFilas.appendChild(a)
        m.menuFilas.appendChild(b)
    end for
    m.menuMarca.translation = [12, 66 + m.fila * 44]
end sub

sub abrirMenu()
    m.menuAbierto = true
    pintarMenu()
    m.menu.visible = true
    m.menu.setFocus(true)
    redibujar()
end sub

sub cerrarMenu()
    m.menuAbierto = false
    m.menu.visible = false
    guardarOpciones()
    m.ci = -2   ' fuerza a redibujar el subtítulo que toque
    if m.video.visible then m.video.setFocus(true) else m.top.setFocus(true)
end sub

function rotar(v as Integer, total as Integer, paso as Integer) as Integer
    return (v + paso + total) mod total
end function

sub cambiarFila(paso as Integer)
    if m.fila = 0 then
        m.op.mostrar = 1 - m.op.mostrar
    else if m.fila = 1 then
        m.op.tamano = rotar(m.op.tamano, m.tamanos.Count(), paso)
    else if m.fila = 2 then
        m.op.estilo = rotar(m.op.estilo, m.estilos.Count(), paso)
    else if m.fila = 3 then
        m.op.color = rotar(m.op.color, m.colores.Count(), paso)
    else if m.fila = 4 then
        m.op.posicion = rotar(m.op.posicion, m.posiciones.Count(), paso)
    else if m.fila = 5 then
        m.op.desfase = m.op.desfase + paso * 250
    else if m.fila = 6 then
        actual = modoActual()
        i = 0
        for k = 0 to m.modos.Count() - 1
            if m.modos[k] = actual then i = k
        end for
        ponerModo(m.modos[rotar(i, m.modos.Count(), paso)])
    end if
    pintarMenu()
    if m.op.mostrar = 1 then redibujar() else dibujar("")
end sub

' ---------- estados del video ----------
sub alCambiarEstado()
    s = m.video.state
    if s = "error" then
        m.video.visible = false
        dibujar("")
        m.vista = "inicio"
        m.top.setFocus(true)
        m.estado.text = "No se pudo reproducir (" + m.video.errorCode.ToStr() + "): " + m.video.errorMsg
    else if s = "finished" then
        volverAEspera("Terminó. Esperando otro video desde la Mac.")
    end if
end sub

sub volverAEspera(mensaje as String)
    if m.menuAbierto then cerrarMenu()
    m.video.control = "stop"
    m.video.visible = false
    m.relojSubs.control = "stop"
    m.ci = -1
    dibujar("")
    m.estado.text = mensaje
    m.vista = "inicio"
    m.top.setFocus(true)
end sub

' ---------- control remoto ----------
function onKeyEvent(tecla as String, presionada as Boolean) as Boolean
    if not presionada then return false
    if m.menuAbierto then
        if tecla = "up" then
            m.fila = rotar(m.fila, 7, -1)
            pintarMenu()
        else if tecla = "down" then
            m.fila = rotar(m.fila, 7, 1)
            pintarMenu()
        else if tecla = "left" then
            cambiarFila(-1)
        else if tecla = "right" then
            cambiarFila(1)
        else if tecla = "back" or tecla = "OK" then
            cerrarMenu()
        else if tecla = "options" then
            cerrarMenu()
            return false   ' deja pasar ✱ a los ajustes de imagen de la tele
        end if
        return true
    end if
    if tecla = "options" then return false
    if m.vista = "patron" then return teclaPatron(tecla)
    if m.vista = "ficha" then return teclaFicha(tecla)
    if not m.video.visible then return teclaInicio(tecla)
    if tecla = "down" then
        abrirMenu()
        return true
    end if
    if tecla = "up" then
        siguienteModo()
        return true
    end if
    if tecla = "back" then
        volverAEspera("Detenido. Esperando un video desde la Mac.")
        return true
    end if
    return false
end function
