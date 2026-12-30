"""
detector.py - Detección de la licencia y disparo automático por cambio de escena.

Cuándo toma la foto (no depende solo de ver el contorno de la tarjeta):
  1. Mide el MOVIMIENTO entre cuadros (mano colocando/cambiando la licencia).
  2. Cuando la escena queda QUIETA 'segundos_estable', la compara con la última escena atendida:
       - igual que antes            -> no hace nada (misma licencia o zona vacía)
       - igual al FONDO vacío        -> "esperando licencia" (aprende el fondo solo)
       - distinta y con contenido    -> CAPTURA (licencia nueva o cambiada)
  3. Nota el cambio de una licencia por otra aunque no la retiren (comparación por celdas).
"""
import time

import cv2
import numpy as np

ANCHO_SALIDA, ALTO_SALIDA = 1280, 807


def ordenar_puntos(pts):
    pts = np.array(pts).reshape(4, 2).astype("float32")
    s, d = pts.sum(axis=1), np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], dtype="float32")


def zona_px(frame, zona):
    h, w = frame.shape[:2]
    if not zona:
        return 0, 0, w, h
    x0, y0, x1, y1 = zona
    x0, x1 = sorted((int(max(0, min(1, x0)) * w), int(max(0, min(1, x1)) * w)))
    y0, y1 = sorted((int(max(0, min(1, y0)) * h), int(max(0, min(1, y1)) * h)))
    if x1 - x0 < 20 or y1 - y0 < 20:
        return 0, 0, w, h
    return x0, y0, x1, y1


def recortar(frame, zona):
    x0, y0, x1, y1 = zona_px(frame, zona)
    return frame[y0:y1, x0:x1], (x0, y0)


def nitidez(img):
    gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    if gris.shape[1] > 900:
        gris = cv2.resize(gris, (900, int(gris.shape[0] * 900 / gris.shape[1])))
    return float(cv2.Laplacian(gris, cv2.CV_64F).var())


def contenido(img):
    gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    gris = cv2.resize(gris, (400, max(1, int(gris.shape[0] * 400 / max(gris.shape[1], 1)))))
    return float(np.count_nonzero(cv2.Canny(cv2.GaussianBlur(gris, (3, 3), 0), 60, 160))) / gris.size


def _candidatos(gris):
    yield cv2.dilate(cv2.Canny(gris, 30, 100), np.ones((3, 3), np.uint8), iterations=2)
    yield cv2.dilate(cv2.Canny(gris, 60, 180), np.ones((3, 3), np.uint8), iterations=2)
    _, otsu = cv2.threshold(gris, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    k = np.ones((7, 7), np.uint8)
    yield cv2.morphologyEx(otsu, cv2.MORPH_CLOSE, k)
    yield cv2.morphologyEx(255 - otsu, cv2.MORPH_CLOSE, k)


def buscar_tarjeta(frame, zona=None):
    """Esquinas (coordenadas del cuadro completo) de la tarjeta con proporción de licencia, o None."""
    region, (ox, oy) = recortar(frame, zona)
    h, w = region.shape[:2]
    escala = 800.0 / max(h, w) if max(h, w) > 800 else 1.0
    peq = cv2.resize(region, None, fx=escala, fy=escala) if escala != 1.0 else region
    area_total = peq.shape[0] * peq.shape[1]
    gris = cv2.GaussianBlur(cv2.cvtColor(peq, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    mejor, mejor_puntos = None, 0.0
    for mascara in _candidatos(gris):
        contornos, _ = cv2.findContours(mascara, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in contornos:
            area = cv2.contourArea(c)
            if area < 0.03 * area_total or area > 0.97 * area_total:
                continue
            aprox = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
            if len(aprox) != 4:
                rect = cv2.minAreaRect(c)
                if area / max(rect[1][0] * rect[1][1], 1) < 0.80:
                    continue
                aprox = cv2.boxPoints(rect)
            p = ordenar_puntos(aprox)
            ancho = (np.linalg.norm(p[1] - p[0]) + np.linalg.norm(p[2] - p[3])) / 2
            alto = (np.linalg.norm(p[3] - p[0]) + np.linalg.norm(p[2] - p[1])) / 2
            if min(ancho, alto) == 0:
                continue
            prop = max(ancho, alto) / min(ancho, alto)
            if 1.30 <= prop <= 1.90:
                puntos = area * float(np.exp(-3.0 * abs(prop - 1.585)))
                if puntos > mejor_puntos:
                    mejor, mejor_puntos = p, puntos
    if mejor is None:
        return None
    return mejor / escala + np.array([ox, oy], dtype="float32")


def enderezar(frame, esquinas):
    p = ordenar_puntos(esquinas)
    if np.linalg.norm(p[3] - p[0]) > np.linalg.norm(p[1] - p[0]):
        p = np.array([p[3], p[0], p[1], p[2]], dtype="float32")
    destino = np.array([[0, 0], [ANCHO_SALIDA - 1, 0], [ANCHO_SALIDA - 1, ALTO_SALIDA - 1], [0, ALTO_SALIDA - 1]],
                       dtype="float32")
    return cv2.warpPerspective(frame, cv2.getPerspectiveTransform(p, destino), (ANCHO_SALIDA, ALTO_SALIDA))


def imagen_para_ocr(frame, esquinas, zona=None):
    if esquinas is not None:
        return enderezar(frame, esquinas)
    return recortar(frame, zona)[0].copy()


def _mini(img, ancho=200):
    gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    gris = cv2.resize(gris, (ancho, max(1, int(gris.shape[0] * ancho / max(gris.shape[1], 1)))),
                      interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(gris, (5, 5), 0)


def _firma(img, ancho=192):
    gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    gris = cv2.resize(gris, (ancho, max(8, int(gris.shape[0] * ancho / max(gris.shape[1], 1)))),
                      interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(gris, (3, 3), 0)


def _celdas(a, b, umbral=12):
    """% de celdas de 8x8 que cambiaron claramente (robusto al ruido; sensible a otra licencia)."""
    if a is None or b is None or a.shape != b.shape:
        return 100.0
    d = cv2.absdiff(a, b).astype(np.float32)
    h, w = (d.shape[0] // 8) * 8, (d.shape[1] // 8) * 8
    c = d[:h, :w].reshape(h // 8, 8, w // 8, 8).mean(axis=(1, 3))
    return float(np.mean(c > umbral) * 100)


def _dif(a, b):
    if a is None or b is None or a.shape != b.shape:
        return 999.0
    return float(np.mean(cv2.absdiff(a, b)))


class DisparadorAutomatico:
    def __init__(self, segundos_estable=1.2, umbral_movimiento=3.0, umbral_cambio=6.0, nitidez_minima=25,
                 umbral_contenido=0.02, segundos_max_borrosa=3.0, umbral_celdas=3.0, **_):
        self.segundos_estable = float(segundos_estable)
        self.umbral_mov = float(umbral_movimiento)
        self.umbral_cambio = float(umbral_cambio)
        self.nitidez_min = float(nitidez_minima)
        self.umbral_contenido = float(umbral_contenido)
        self.max_borrosa = float(segundos_max_borrosa)
        self.umbral_celdas = float(umbral_celdas)
        self.reiniciar()

    def reiniciar(self):
        self._prev = None
        self._prev_escena = None
        self._estable_desde = None
        self._ref = None
        self._ref_licencia = False
        self._ref_esquinas = None
        self._ref_firma = None
        self._ref_escena = None
        self._fondo = None
        self.info = {}

    def evaluar(self, frame, esquinas, zona=None, ahora=None):
        ahora = time.time() if ahora is None else ahora
        region, _ = recortar(frame, zona)
        m = _mini(region)
        escena = _firma(region, 320)
        mov = _dif(m, self._prev)
        # movimiento localizado (una mano sobre la licencia cambia poco el promedio pero muchas celdas)
        mov_celdas = _celdas(escena, self._prev_escena)
        self._prev, self._prev_escena = m, escena
        self.info = {"mov": mov, "mov_celdas": mov_celdas}
        if mov > self.umbral_mov or mov_celdas > 1.0:
            self._estable_desde = None
            return False, "Movimiento..."
        if self._estable_desde is None:
            self._estable_desde = ahora
        quieto = ahora - self._estable_desde
        if quieto < self.segundos_estable:
            return False, "Estabilizando..."

        firma = _firma(enderezar(frame, esquinas)) if esquinas is not None else None
        d_ref = _dif(m, self._ref)
        d_fondo = _dif(m, self._fondo)
        c_ref = _celdas(escena, self._ref_escena)
        cont = contenido(region)
        self.info.update(cambio=d_ref, celdas=c_ref, fondo=d_fondo, contenido=cont)

        misma = d_ref < self.umbral_cambio and c_ref < self.umbral_celdas
        if misma and self._ref_licencia and esquinas is not None and self._ref_esquinas is not None:
            desplazada = float(np.max(np.abs(esquinas - self._ref_esquinas))) > 0.04 * frame.shape[1]
            otra_firma = _celdas(firma, self._ref_firma) >= self.umbral_celdas
            misma = not (desplazada or otra_firma)
        if misma:
            return False, ("Licencia ya leída - cámbiela o retírela" if self._ref_licencia else "Esperando licencia...")

        if esquinas is not None:
            hay = True
        elif self._fondo is not None:
            hay = d_fondo >= self.umbral_cambio and cont >= self.umbral_contenido * 0.5
        else:
            hay = cont >= self.umbral_contenido
        if not hay:
            self._fondo = m
            self._ref, self._ref_licencia, self._ref_esquinas, self._ref_firma = m, False, None, None
            self._ref_escena = escena
            return False, "Esperando licencia..."

        img = enderezar(frame, esquinas) if esquinas is not None else region
        nit = nitidez(img)
        self.info["nitidez"] = nit
        if nit < self.nitidez_min and quieto < self.segundos_estable + self.max_borrosa:
            return False, f"Enfocando ({nit:.0f})..."
        self._ref, self._ref_licencia, self._ref_esquinas, self._ref_firma = m, True, esquinas, firma
        self._ref_escena = escena
        return True, "¡Capturada!"
