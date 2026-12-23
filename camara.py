"""
camara.py - Conexión a NVR / cámaras IP Hikvision.
  RTSP:  rtsp://usuario:clave@IP:554/Streaming/Channels/101  (101 = canal 1 principal, 102 = substream;
         en NVR: canal 5 -> 501, canal 12 -> 1201)
  ISAPI: foto JPG en resolución completa (ruta directa o por proxy del NVR).
"""
import os
import threading
import time
from urllib.parse import quote

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")

import cv2
import numpy as np

try:
    import requests
    from requests.auth import HTTPBasicAuth, HTTPDigestAuth
except ImportError:
    requests = None


def id_stream(canal, stream="principal"):
    return f"{int(canal)}{'01' if stream == 'principal' else '02'}"


def url_rtsp(cam):
    u, c = quote(cam["usuario"], safe=""), quote(cam["contrasena"], safe="")
    sid = id_stream(cam.get("canal", 1), cam.get("stream", "principal"))
    return f"rtsp://{u}:{c}@{cam['ip']}:{int(cam.get('puerto_rtsp', 554))}/Streaming/Channels/{sid}"


def urls_snapshot(cam):
    sid = id_stream(cam.get("canal", 1), "principal")
    base = f"http://{cam['ip']}:{int(cam.get('puerto_http', 80))}/ISAPI"
    return [f"{base}/Streaming/channels/{sid}/picture",
            f"{base}/ContentMgmt/StreamingProxy/channels/{sid}/picture"]


_url_buena = {}


def snapshot_isapi(cam, timeout=5):
    if requests is None or cam.get("archivo"):
        return None
    clave = (cam["ip"], cam.get("canal"))
    urls = urls_snapshot(cam)
    if clave in _url_buena:  # probar primero la que ya funcionó
        urls = [_url_buena[clave]] + [u for u in urls if u != _url_buena[clave]]
    for url in urls:
        for auth in (HTTPDigestAuth, HTTPBasicAuth):
            try:
                r = requests.get(url, auth=auth(cam["usuario"], cam["contrasena"]), timeout=timeout)
                if r.status_code == 200 and r.content:
                    img = cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
                    if img is not None:
                        _url_buena[clave] = url
                        return img
            except Exception:
                pass
    return None


def probar_conexion(cam):
    """(ok, mensaje, cuadro) para el botón 'Probar conexión'."""
    cap = cv2.VideoCapture(cam.get("archivo") or url_rtsp(cam), cv2.CAP_FFMPEG)
    ok, frame = cap.read() if cap.isOpened() else (False, None)
    cap.release()
    if not ok:
        return False, ("No se pudo abrir el video. Revise IP, usuario, contraseña, canal y que RTSP "
                       "esté habilitado (puerto 554)."), None
    msg = f"Video OK: {frame.shape[1]}x{frame.shape[0]}"
    foto = snapshot_isapi(cam)
    msg += (f" | Foto ISAPI OK: {foto.shape[1]}x{foto.shape[0]}" if foto is not None
            else " | Foto ISAPI no disponible (se usará el video, funciona igual)")
    return True, msg, frame


class Camara:
    """Lector RTSP en segundo plano: conserva el cuadro más reciente y se reconecta solo."""

    def __init__(self, cam):
        self.cam = cam
        self.es_archivo = bool(cam.get("archivo"))
        self.url = cam.get("archivo") or url_rtsp(cam)
        self._cap = None
        self._frame = None
        self._lock = threading.Lock()
        self._activo = False
        self._hilo = None
        self.estado = "desconectada"

    def iniciar(self):
        self._activo = True
        self._hilo = threading.Thread(target=self._bucle, daemon=True)
        self._hilo.start()

    def detener(self):
        self._activo = False
        if self._hilo:
            self._hilo.join(timeout=3)
        if self._cap is not None:
            self._cap.release()

    def _bucle(self):
        while self._activo:
            if self._cap is None or not self._cap.isOpened():
                self.estado = "conectando..."
                self._cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)
                self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                if not self._cap.isOpened():
                    self._cap = None
                    self.estado = "sin conexión (reintentando)"
                    time.sleep(3)
                    continue
                self.estado = "en vivo"
            ok, frame = self._cap.read()
            if not ok and self.es_archivo:
                self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                continue
            if not ok:
                self.estado = "señal perdida (reconectando)"
                self._cap.release()
                self._cap = None
                time.sleep(1)
                continue
            if self.es_archivo:
                time.sleep(1 / 25)
            with self._lock:
                self._frame = frame

    def cuadro(self):
        with self._lock:
            return None if self._frame is None else self._frame.copy()

    def snapshot_isapi(self, timeout=5):
        return snapshot_isapi(self.cam, timeout)
