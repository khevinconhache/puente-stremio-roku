' Puente Stremio: recibe por ECP la direccion de un video y lo reproduce.
' Lanzamiento:  POST http://ROKU:8060/launch/dev?contentId=<url>&mediaType=movie
' Ya abierto:   POST http://ROKU:8060/input?contentId=<url>&mediaType=movie
sub Main(args as Dynamic)
    screen = CreateObject("roSGScreen")
    port = CreateObject("roMessagePort")
    screen.setMessagePort(port)
    scene = screen.CreateScene("MainScene")
    screen.show()

    entrada = CreateObject("roInput")
    entrada.setMessagePort(port)

    if args <> invalid and args.contentId <> invalid then scene.pedido = args

    while true
        msg = wait(0, port)
        t = type(msg)
        if t = "roSGScreenEvent"
            if msg.isScreenClosed() then return
        else if t = "roInputEvent"
            info = msg.getInfo()
            if info <> invalid and info.contentId <> invalid then scene.pedido = info
        end if
    end while
end sub
