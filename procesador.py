"""procesador.py - Un punto de registro = cámara + detección + OCR + guardado, en su propio hilo."""
import os
import queue
import threading
import time
from datetime import datetime

import cv2

import ocr_licencia
from camara import Camara
from detector import DisparadorAutomatico, buscar_tarjeta, enderezar


class PuntoRegistro:
    def __init__(self, cam_conf, config, bd, cola: queue.Queue, carpeta_fotos):
        self.nombre = cam_conf["nombre"]
        self.config, self.bd, self.cola, self.carpeta = config, bd, cola, carpeta_fotos
        self.camara = Camara(cam_conf)
        self.disparador = DisparadorAutomatico(config.get("segundos_estable", 1.5),
                                               config.get("segundos_entre_capturas", 8),
                                               config.get("nitidez_minima", 60))
        self.esquinas = None
        self.mensaje = "Iniciando..."
        self.automatico = config.get("captura_automatica", True)
        self._forzar = False
        self._activo = False

    def iniciar(self):
        self._activo = True
        self.camara.iniciar()
        threading.Thread(target=self._bucle, daemon=True).start()

    def detener(self):
        self._activo = False
        self.camara.detener()

    def capturar_ahora(self):
        self._forzar = True

    def _bucle(self):
        while self._activo:
            frame = self.camara.cuadro()
            if frame is None:
                self.mensaje = self.camara.estado
                time.sleep(0.2)
                continue
            try:
                esquinas = buscar_tarjeta(frame)
            except Exception:
                esquinas = None
            self.esquinas = esquinas
            if self._forzar:
                self._forzar = False
                self._procesar(frame, esquinas)
            elif self.automatico:
                disparar, self.mensaje = self.disparador.evaluar(frame, esquinas)
                if disparar:
                    self._procesar(frame, esquinas)
            else:
                self.mensaje = "Licencia detectada" if esquinas is not None else "Modo manual"
            time.sleep(0.15)

    def _procesar(self, frame, esquinas):
        self.mensaje = "Leyendo datos (OCR)..."
        if self.config.get("usar_snapshot_isapi", True):
            foto = self.camara.snapshot_isapi()
            if foto is not None:
                e2 = buscar_tarjeta(foto)
                if e2 is not None:
                    frame, esquinas = foto, e2
        recorte = enderezar(frame, esquinas) if esquinas is not None else frame
        try:
            datos = procesar_imagen(recorte, self.nombre, self.config, self.bd, self.carpeta)
        except Exception as ex:
            datos = {"error": str(ex), "punto": self.nombre}
        self.cola.put(datos)
        self.mensaje = "Registro guardado" if "id" in datos else (datos.get("aviso") or datos.get("error", ""))


def procesar_imagen(recorte, punto, config, bd, carpeta):
    if not ocr_licencia.TESSERACT_ACTUAL:
        raise RuntimeError("Tesseract OCR no está disponible (ver Configuración > OCR)")
    datos = ocr_licencia.analizar(recorte, config.get("idioma_ocr", "spa+eng"))
    datos["punto"] = punto
    if bd.duplicado_reciente(datos["cui"], punto, config.get("minutos_duplicado", 5)):
        datos["aviso"] = f"Licencia {datos['cui']} ya registrada hace pocos minutos (no se duplicó)"
        return datos
    ahora = datetime.now()
    sub = os.path.join(carpeta, ahora.strftime("%Y-%m-%d"))
    os.makedirs(sub, exist_ok=True)
    seguro = "".join(ch if ch.isalnum() else "_" for ch in punto)[:20]
    ruta = os.path.abspath(os.path.join(sub, f"{ahora:%H%M%S}_{seguro}_{(datos['cui'] or 'sincui').replace(' ', '')}.jpg"))
    ok, buf = cv2.imencode(".jpg", recorte, [cv2.IMWRITE_JPEG_QUALITY, 92])  # soporta rutas con acentos
    if ok:
        buf.tofile(ruta)
    datos["foto"] = ruta
    datos["fecha_hora"] = ahora.strftime("%Y-%m-%d %H:%M:%S")
    datos["id"] = bd.insertar(datos)
    return datos
