"""Genera atajos de iPhone (.shortcut firmados) que le hablan directo a la tele.

No pasan por la Mac: funcionan con la Mac apagada, siempre que el iPhone
esté en el Wi-Fi de la casa. Uso: python3 -I generar_atajos_iphone.py
"""
import os, plistlib, subprocess, uuid, json

BASE = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(BASE, "iPhone")
try:
    ROKU = json.load(open(os.path.join(os.path.dirname(BASE), "config.json"))).get("roku", "")
except Exception:
    ROKU = ""
if not ROKU:
    raise SystemExit("Falta la dirección de la tele en config.json")
ECP = f"http://{ROKU}:8060"


def post(url):
    return {"WFWorkflowActionIdentifier": "is.workflow.actions.downloadurl",
            "WFWorkflowActionParameters": {"WFURL": url, "WFHTTPMethod": "POST", "UUID": str(uuid.uuid4()).upper()}}


def pausa(seg):
    return {"WFWorkflowActionIdentifier": "is.workflow.actions.delay",
            "WFWorkflowActionParameters": {"WFDelayTime": seg}}


def atajo(acciones, glifo=59511, color=4282601983, compartir=False):
    d = {"WFWorkflowActions": acciones, "WFWorkflowClientVersion": "2605.0.5",
         "WFWorkflowMinimumClientVersion": 900, "WFWorkflowMinimumClientVersionString": "900",
         "WFWorkflowIcon": {"WFWorkflowIconGlyphNumber": glifo, "WFWorkflowIconStartColor": color},
         "WFWorkflowImportQuestions": [], "WFWorkflowOutputContentItemClasses": [],
         "WFWorkflowHasShortcutInputVariables": compartir,
         "WFWorkflowTypes": ["ActionExtension"] if compartir else [],
         "WFWorkflowInputContentItemClasses": ["WFURLContentItem", "WFStringContentItem"]}
    if compartir:
        d["WFWorkflowHasOutputFallback"] = False
    return d


def encender_y(app):
    return [post(f"{ECP}/keypress/PowerOn"), pausa(3), post(f"{ECP}/launch/{app}")]


def youtube():
    """Atajo de compartir: toma el enlace de YouTube y lo abre en la tele."""
    m_uuid, g_uuid = str(uuid.uuid4()).upper(), str(uuid.uuid4()).upper()
    entrada = {"Value": {"Type": "ExtensionInput"}, "WFSerializationType": "WFTextTokenAttachment"}
    grupo = {"Value": {"string": "￼",
                       "attachmentsByRange": {"{0, 1}": {"Type": "ActionOutput", "OutputUUID": g_uuid,
                                                         "OutputName": "Grupo"}}},
             "WFSerializationType": "WFTextTokenString"}
    url = {"Value": {"string": f"{ECP}/launch/837?contentId=￼&mediaType=live",
                     "attachmentsByRange": {f"{{{len(ECP) + len('/launch/837?contentId=')}, 1}}":
                                            {"Type": "ActionOutput", "OutputUUID": g_uuid, "OutputName": "Grupo"}}},
           "WFSerializationType": "WFTextTokenString"}
    acciones = [
        {"WFWorkflowActionIdentifier": "is.workflow.actions.text.match",
         "WFWorkflowActionParameters": {"UUID": m_uuid, "text": entrada,
                                        "WFMatchTextPattern": r"(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})"}},
        {"WFWorkflowActionIdentifier": "is.workflow.actions.text.match.getgroup",
         "WFWorkflowActionParameters": {"UUID": g_uuid, "WFGroupIndex": 1,
                                        "matches": {"Value": {"Type": "ActionOutput", "OutputUUID": m_uuid,
                                                              "OutputName": "Coincidencias"},
                                                    "WFSerializationType": "WFTextTokenAttachment"}}},
        post(f"{ECP}/keypress/PowerOn"), pausa(3),
        {"WFWorkflowActionIdentifier": "is.workflow.actions.downloadurl",
         "WFWorkflowActionParameters": {"WFURL": url, "WFHTTPMethod": "POST", "UUID": str(uuid.uuid4()).upper()}},
    ]
    return atajo(acciones, compartir=True)


ATAJOS = {
    "Encender la tele": atajo([post(f"{ECP}/keypress/PowerOn")]),
    "Apagar la tele": atajo([post(f"{ECP}/keypress/PowerOff")]),
    "Tele Switch": atajo(encender_y("tvinput.hdmi2")),
    "Tele Stremio": atajo(encender_y("dev")),
    "Tele Netflix": atajo(encender_y("12")),
    "Tele YouTube": atajo(encender_y("837")),
    "Silenciar la tele": atajo([post(f"{ECP}/keypress/VolumeMute")]),
    "Ver en la tele": youtube(),
}


def main():
    os.makedirs(SALIDA, exist_ok=True)
    for nombre, d in ATAJOS.items():
        crudo = os.path.join(SALIDA, f".{nombre}.sin_firmar.shortcut")
        final = os.path.join(SALIDA, f"{nombre}.shortcut")
        with open(crudo, "wb") as f:
            plistlib.dump(d, f, fmt=plistlib.FMT_BINARY)
        r = subprocess.run(["shortcuts", "sign", "--mode", "anyone", "--input", crudo, "--output", final],
                           capture_output=True, text=True)
        os.remove(crudo)
        print(("ok   " if r.returncode == 0 and os.path.exists(final) else "FALLA ") + nombre, r.stderr.strip()[:200])


if __name__ == "__main__":
    main()
