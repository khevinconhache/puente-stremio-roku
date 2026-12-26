' Utilidades del Puente: pantalla de inicio, patrones de calibración y ficha técnica.

sub initUtilidades()
    m.vista = "inicio"
    m.opcionInicio = 0
    m.inicioMarca = m.top.findNode("inicioMarca")

    m.videoPatron = m.top.findNode("videoPatron")
    m.videoPatron.observeField("state", "alEstadoPatron")
    m.patronImg = m.top.findNode("patronImg")
    m.patronInfo = m.top.findNode("patronInfo")
    m.patronNombre = m.top.findNode("patronNombre")
    m.patronTexto = m.top.findNode("patronTexto")
    m.patronReloj = m.top.findNode("patronReloj")
    m.patronReloj.observeField("fire", "ocultarInfoPatron")
    m.patron = 0
    m.patrones = [
        { a: "01_negro", n: "1 · Negro (Brillo)", t: "Las barras 1 y 2 están por debajo del negro y no deben verse. La 3 debe asomarse apenas y la 4 y la 5 verse claras. Si la 3 no se ve, sube Brillo; si se ven la 1 o la 2, bájalo." },
        { a: "02_blanco", n: "2 · Blanco (Contraste)", t: "Las barras 1 a 4 llegan al blanco de referencia y deben distinguirse entre sí. Las 5 a 7 están por encima del blanco y pueden fundirse con la 4. Si la 3 y la 4 se funden, baja Contraste." },
        { a: "03_grises", n: "3 · Grises (Temperatura de color)", t: "Todo debe verse gris neutro, sin tinte azul, verde ni rosado, y la rampa de arriba sin escalones marcados. Si tira a azul, elige Temperatura de color Cálida." },
        { a: "04_color", n: "4 · Barras de color (Color y Tinte)", t: "Los colores deben verse llenos sin brillar de más ni correrse en los bordes. El amarillo no debe verse verdoso ni el rojo anaranjado." },
        { a: "05_nitidez", n: "5 · Nitidez", t: "Baja Nitidez hasta que alrededor de la cruz y de los marcos no aparezca un borde claro. Los bloques de 1 px deben verse como rayas finas, sin ondas ni rayas de colores." },
        { a: "06_bordes", n: "6 · Bordes (Tamaño de imagen)", t: "La línea blanca más externa debe verse en los cuatro bordes. Si falta, la tele recorta la imagen: cambia Tamaño de imagen a Directo o Auto." }
    ]

    m.ficha = m.top.findNode("ficha")
    m.fichaLineas = m.top.findNode("fichaLineas")
    m.fichaPie = m.top.findNode("fichaPie")
    m.fichaPagina = 0
    m.fichaTexto = []
    pintarInicio()
end sub

' ---------- inicio ----------
sub pintarInicio()
    m.inicioMarca.translation = [390, 382 + m.opcionInicio * 60]
end sub

function teclaInicio(tecla as String) as Boolean
    if tecla = "up" or tecla = "down" then
        m.opcionInicio = 1 - m.opcionInicio
        pintarInicio()
        return true
    else if tecla = "OK" then
        if m.opcionInicio = 0 then abrirPatrones(0) else abrirFicha()
        return true
    end if
    return false
end function

' Pedidos especiales por ECP: contentId=puente:patrones[:N] o puente:ficha
function pedidoInterno(url as String) as Boolean
    if Left(url, 7) <> "puente:" then return false
    partes = Mid(url, 8).Split(":")
    if partes[0] = "ficha" then
        abrirFicha()
    else if partes[0] = "patrones" then
        n = 0
        if partes.Count() > 1 then n = Int(Val(partes[1])) - 1
        abrirPatrones(n)
    else if partes[0] = "inicio" then
        cerrarUtilidades()
    end if
    return true
end function

sub cerrarUtilidades()
    m.videoPatron.control = "stop"
    m.videoPatron.visible = false
    m.patronImg.visible = false
    m.patronInfo.visible = false
    m.ficha.visible = false
    m.vista = "inicio"
    m.top.setFocus(true)
end sub

' ---------- patrones ----------
sub abrirPatrones(n as Integer)
    if m.video.visible then volverAEspera("Esperando un video desde la Mac.")
    m.ficha.visible = false
    m.vista = "patron"
    m.top.setFocus(true)
    mostrarPatron(n)
end sub

sub mostrarPatron(n as Integer)
    total = m.patrones.Count()
    m.patron = (n + total) mod total
    p = m.patrones[m.patron]
    m.patronImg.visible = false
    c = CreateObject("roSGNode", "ContentNode")
    c.url = "pkg:/patrones/" + p.a + ".mp4"
    c.streamFormat = "mp4"
    m.videoPatron.control = "stop"
    m.videoPatron.content = c
    m.videoPatron.visible = true
    m.videoPatron.control = "play"
    m.patronNombre.text = p.n
    m.patronTexto.text = p.t
    mostrarInfoPatron()
    print "[puente] patron "; p.a
end sub

sub alEstadoPatron()
    if m.videoPatron.state = "error" and m.vista = "patron" then
        ' respaldo: la imagen en el plano gráfico
        print "[puente] patron en video fallo: "; m.videoPatron.errorMsg
        m.videoPatron.visible = false
        m.patronImg.uri = "pkg:/patrones/" + m.patrones[m.patron].a + ".png"
        m.patronImg.visible = true
    end if
end sub

sub mostrarInfoPatron()
    m.patronInfo.visible = true
    m.patronReloj.control = "stop"
    m.patronReloj.control = "start"
end sub

sub ocultarInfoPatron()
    m.patronInfo.visible = false
end sub

function teclaPatron(tecla as String) as Boolean
    if tecla = "right" or tecla = "down" or tecla = "fastforward" then
        mostrarPatron(m.patron + 1)
    else if tecla = "left" or tecla = "up" or tecla = "rewind" then
        mostrarPatron(m.patron - 1)
    else if tecla = "OK" then
        if m.patronInfo.visible then ocultarInfoPatron() else mostrarInfoPatron()
    else if tecla = "back" then
        cerrarUtilidades()
    else
        return false
    end if
    return true
end function

' ---------- ficha técnica ----------
function valorTexto(v as Dynamic) as String
    t = type(v)
    if v = invalid then return "—"
    if t = "roBoolean" or t = "Boolean" then
        if v then return "sí" else return "no"
    end if
    if t = "roAssociativeArray" then
        partes = []
        for each k in v
            partes.Push(k + "=" + valorTexto(v[k]))
        end for
        return partes.Join(", ")
    end if
    if t = "roArray" then
        partes = []
        for each x in v
            partes.Push(valorTexto(x))
        end for
        return partes.Join(" | ")
    end if
    if GetInterface(v, "ifToStr") <> invalid then return v.ToStr()
    return t
end function

sub agregar(nombre as String, v as Dynamic)
    m.fichaTexto.Push(nombre + ": " + valorTexto(v))
end sub

function decodifica(di as Object, esVideo as Boolean, q as Object) as String
    try
        if esVideo then r = di.CanDecodeVideo(q) else r = di.CanDecodeAudio(q)
        if r <> invalid and r.result = true then return "sí"
        return "no"
    catch e
        return "sin dato"
    end try
end function

sub armarFicha()
    m.fichaTexto = []
    di = CreateObject("roDeviceInfo")
    try
        agregar("Modelo", di.GetModelDisplayName() + " (" + di.GetModel() + ")")
    catch e
    end try
    try
        v = di.GetOSVersion()
        agregar("Roku OS", v.major + "." + v.minor + "." + v.revision + " build " + v.build)
    catch e
    end try
    try
        agregar("Tipo de pantalla", di.GetDisplayType())
    catch e
    end try
    try
        agregar("Modo de video", di.GetVideoMode())
    catch e
    end try
    try
        agregar("Tamaño de pantalla", di.GetDisplaySize())
    catch e
    end try
    try
        agregar("Proporción", di.GetDisplayAspectRatio())
    catch e
    end try
    try
        agregar("Interfaz gráfica", di.GetUIResolution())
    catch e
    end try
    try
        agregar("Panel", di.GetDisplayProperties())
    catch e
    end try
    try
        agregar("Plataforma gráfica", di.GetGraphicsPlatform())
    catch e
    end try

    videos = [
        { n: "H.264 High 4.1", q: { Codec: "mpeg4 avc", Profile: "high", Level: "4.1" } },
        { n: "H.264 High 5.1", q: { Codec: "mpeg4 avc", Profile: "high", Level: "5.1" } },
        { n: "HEVC Main 4.1", q: { Codec: "hevc", Profile: "main", Level: "4.1" } },
        { n: "HEVC Main 10 4.1", q: { Codec: "hevc", Profile: "main 10", Level: "4.1" } },
        { n: "HEVC Main 10 5.1", q: { Codec: "hevc", Profile: "main 10", Level: "5.1" } },
        { n: "VP9", q: { Codec: "vp9" } },
        { n: "VP9 perfil 2", q: { Codec: "vp9", Profile: "2" } },
        { n: "AV1", q: { Codec: "av1" } },
        { n: "MPEG-2", q: { Codec: "mpeg2" } }
    ]
    partes = []
    for each x in videos
        partes.Push(x.n + " " + decodifica(di, true, x.q))
    end for
    m.fichaTexto.Push("Video: " + partes.Join(" · "))
    partes = []
    for each c in ["aac", "mp3", "ac3", "eac3", "dts", "flac", "opus", "alac", "truehd"]
        partes.Push(c + " " + decodifica(di, false, { Codec: c }))
    end for
    m.fichaTexto.Push("Audio: " + partes.Join(" · "))
    try
        agregar("Salida de audio", di.GetAudioOutputChannel())
    catch e
    end try
    try
        agregar("Conexión", di.GetConnectionType())
    catch e
    end try
    try
        agregar("Red", di.GetConnectionInfo())
    catch e
    end try
    try
        agregar("Enlace", di.GetLinkStatus())
    catch e
    end try
    try
        agregar("Internet", di.GetInternetStatus())
    catch e
    end try
    for each l in m.fichaTexto
        print "[ficha] "; l
    end for
end sub

function partirTexto(t as String, ancho as Integer) as Object
    ' corta por comas o espacios para que cada línea quepa
    lineas = []
    while Len(t) > ancho
        corte = ancho
        for k = ancho to Int(ancho / 2) step -1
            ch = Mid(t, k, 1)
            if ch = " " or ch = "," then
                corte = k
                exit for
            end if
        end for
        lineas.Push(Left(t, corte))
        t = "    " + Mid(t, corte + 1).Trim()
    end while
    lineas.Push(t)
    return lineas
end function

sub abrirFicha()
    if m.video.visible then volverAEspera("Esperando un video desde la Mac.")
    m.videoPatron.control = "stop"
    m.videoPatron.visible = false
    m.patronImg.visible = false
    m.patronInfo.visible = false
    armarFicha()
    m.fichaVisual = []
    for each l in m.fichaTexto
        for each p in partirTexto(l, 98)
            m.fichaVisual.Push(p)
        end for
    end for
    m.fichaPagina = 0
    m.vista = "ficha"
    m.ficha.visible = true
    m.top.setFocus(true)
    pintarFicha()
end sub

sub pintarFicha()
    porPagina = 17
    paginas = Int((m.fichaVisual.Count() + porPagina - 1) / porPagina)
    if paginas < 1 then paginas = 1
    m.fichaLineas.removeChildrenIndex(m.fichaLineas.getChildCount(), 0)
    desde = m.fichaPagina * porPagina
    for i = 0 to porPagina - 1
        if desde + i >= m.fichaVisual.Count() then exit for
        l = CreateObject("roSGNode", "Label")
        l.font = "font:SmallestSystemFont"
        l.color = "0xD8D6CFFF"
        l.width = 1120
        l.text = m.fichaVisual[desde + i]
        l.translation = [0, i * 33]
        m.fichaLineas.appendChild(l)
    end for
    m.fichaPie.text = "Página " + (m.fichaPagina + 1).ToStr() + " de " + paginas.ToStr() + " · ▲▼ cambiar página · ← volver"
end sub

function teclaFicha(tecla as String) as Boolean
    porPagina = 17
    paginas = Int((m.fichaVisual.Count() + porPagina - 1) / porPagina)
    if tecla = "down" or tecla = "right" then
        if m.fichaPagina < paginas - 1 then m.fichaPagina = m.fichaPagina + 1
        pintarFicha()
    else if tecla = "up" or tecla = "left" then
        if m.fichaPagina > 0 then m.fichaPagina = m.fichaPagina - 1
        pintarFicha()
    else if tecla = "back" then
        cerrarUtilidades()
    else
        return false
    end if
    return true
end function
