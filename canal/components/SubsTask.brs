' Descarga un WebVTT (o SRT) y lo convierte en una lista de { s, e, t }.
sub init()
    m.top.functionName = "cargar"
end sub

function aSegundos(t as String) as Float
    t = t.Trim().Replace(",", ".")
    s = 0.0
    for each x in t.Split(":")
        s = s * 60 + Val(x)
    end for
    return s
end function

function limpiar(l as String) as String
    l = m.etiquetas.ReplaceAll(l, "")
    l = l.Replace("&amp;", "&").Replace("&lt;", "<").Replace("&gt;", ">").Replace("&nbsp;", " ").Replace("&quot;", Chr(34))
    return l.Trim()
end function

sub cargar()
    m.etiquetas = CreateObject("roRegex", "<[^>]*>|\{[^}]*\}", "")
    ut = CreateObject("roUrlTransfer")
    ut.SetUrl(m.top.url)
    ut.EnableEncodings(true)
    texto = ut.GetToString()
    cues = []
    if texto = invalid or texto = "" then
        m.top.error = "No se pudieron descargar los subtítulos"
        m.top.cues = cues
        return
    end if
    texto = texto.Replace(Chr(13), "")
    for each bloque in texto.Split(Chr(10) + Chr(10))
        lineas = bloque.Split(Chr(10))
        i = -1
        for k = 0 to lineas.Count() - 1
            if Instr(1, lineas[k], "-->") > 0 then
                i = k
                exit for
            end if
        end for
        if i >= 0 then
            partes = lineas[i].Split("-->")
            if partes.Count() >= 2 then
                fin = partes[1].Trim()
                espacio = Instr(1, fin, " ")
                if espacio > 0 then fin = Left(fin, espacio - 1)
                t = ""
                for k = i + 1 to lineas.Count() - 1
                    l = limpiar(lineas[k])
                    if l <> "" then
                        if t <> "" then t = t + Chr(10)
                        t = t + l
                    end if
                end for
                if t <> "" then cues.Push({ s: aSegundos(partes[0]), e: aSegundos(fin), t: t })
            end if
        end if
    end for
    cues.SortBy("s")
    m.top.cues = cues
end sub
