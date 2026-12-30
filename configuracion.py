"""configuracion.py - Lee/guarda config.json dentro de la carpeta de datos (se edita desde la interfaz)."""
import copy
import json
import os

from rutas import dato

PREDETERMINADA = {
    "camaras": [
        {"nombre": "Punto 1", "ip": "192.168.1.64", "puerto_rtsp": 554, "puerto_http": 80,
         "usuario": "admin", "contrasena": "", "canal": 1, "stream": "principal", "activa": True, "zona": None},
        {"nombre": "Punto 2", "ip": "192.168.1.64", "puerto_rtsp": 554, "puerto_http": 80,
         "usuario": "admin", "contrasena": "", "canal": 2, "stream": "principal", "activa": True, "zona": None},
    ],
    "tesseract_cmd": "",
    "idioma_ocr": "spa+eng",
    "usar_snapshot_isapi": True,
    "captura_automatica": True,
    "segundos_estable": 1.2,
    "umbral_movimiento": 3.0,
    "umbral_cambio": 6.0,
    "umbral_contenido": 0.02,
    "nitidez_minima": 25,
    "minutos_duplicado": 5,
    "mostrar_diagnostico": False,
    "plantilla": {},
}


def ruta_config():
    return dato("config.json")


def cargar():
    cfg = copy.deepcopy(PREDETERMINADA)
    if os.path.exists(ruta_config()):
        try:
            with open(ruta_config(), encoding="utf-8") as f:
                cfg.update(json.load(f))
        except (OSError, ValueError):
            pass
    for cam in cfg["camaras"]:
        cam.setdefault("activa", True)
        cam.setdefault("zona", None)
    if cfg.get("nitidez_minima", 25) > 40:
        cfg["nitidez_minima"] = 25
    return cfg


def guardar(cfg):
    with open(ruta_config(), "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def configurada(cfg):
    return any(c.get("contrasena") or c.get("archivo") for c in cfg["camaras"])


def sin_contrasenas(cfg):
    c = copy.deepcopy(cfg)
    for cam in c["camaras"]:
        cam["contrasena"] = "****" if cam.get("contrasena") else ""
    return c
