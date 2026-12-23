"""
detector.py - Detecta la licencia (tarjeta ID-1, 85.6 x 54 mm) en el video, la endereza y decide
cuándo está quieta y nítida para tomar la foto automáticamente.
"""
import time

import cv2
import numpy as np

ANCHO_SALIDA, ALTO_SALIDA = 1280, 807


def ordenar_puntos(pts):
    pts = np.array(pts).reshape(4, 2).astype("float32")
    s, d = pts.sum(axis=1), np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], dtype="float32")


def nitidez(img):
    gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    return float(cv2.Laplacian(gris, cv2.CV_64F).var())


def buscar_tarjeta(frame):
    """Devuelve las 4 esquinas ordenadas de la tarjeta, o None."""
    h, w = frame.shape[:2]
    escala = 800.0 / max(h, w) if max(h, w) > 800 else 1.0
    peq = cv2.resize(frame, None, fx=escala, fy=escala) if escala != 1.0 else frame
    area_total = peq.shape[0] * peq.shape[1]
    gris = cv2.GaussianBlur(cv2.cvtColor(peq, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    bordes = cv2.dilate(cv2.Canny(gris, 40, 120), np.ones((3, 3), np.uint8), iterations=2)
    contornos, _ = cv2.findContours(bordes, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    mejor, mejor_area = None, 0
    for c in contornos:
        area = cv2.contourArea(c)
        if area < 0.03 * area_total or area > 0.95 * area_total:
            continue
        aprox = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        if len(aprox) != 4:
            rect = cv2.minAreaRect(c)  # tolera esquinas redondeadas
            if area / max(rect[1][0] * rect[1][1], 1) < 0.85:
                continue
            aprox = cv2.boxPoints(rect)
        p = ordenar_puntos(aprox)
        ancho = (np.linalg.norm(p[1] - p[0]) + np.linalg.norm(p[2] - p[3])) / 2
        alto = (np.linalg.norm(p[3] - p[0]) + np.linalg.norm(p[2] - p[1])) / 2
        if min(ancho, alto) == 0:
            continue
        if 1.30 <= max(ancho, alto) / min(ancho, alto) <= 1.90 and area > mejor_area:
            mejor, mejor_area = p, area
    return None if mejor is None else mejor / escala


def enderezar(frame, esquinas):
    p = ordenar_puntos(esquinas)
    if np.linalg.norm(p[3] - p[0]) > np.linalg.norm(p[1] - p[0]):  # tarjeta vertical
        p = np.array([p[3], p[0], p[1], p[2]], dtype="float32")
    destino = np.array([[0, 0], [ANCHO_SALIDA - 1, 0], [ANCHO_SALIDA - 1, ALTO_SALIDA - 1], [0, ALTO_SALIDA - 1]],
                       dtype="float32")
    return cv2.warpPerspective(frame, cv2.getPerspectiveTransform(p, destino), (ANCHO_SALIDA, ALTO_SALIDA))


class DisparadorAutomatico:
    """Dispara cuando la tarjeta lleva 'segundos_estable' quieta y nítida.
    Tras una captura exige retirar la licencia (>1 s) antes de capturar otra."""

    def __init__(self, segundos_estable=1.5, segundos_entre_capturas=8, nitidez_minima=60,
                 tolerancia_px=12, segundos_retiro=1.0):
        self.segundos_estable = segundos_estable
        self.segundos_entre = segundos_entre_capturas
        self.nitidez_min = nitidez_minima
        self.tol = tolerancia_px
        self.segundos_retiro = segundos_retiro
        self._ultimas = self._desde = self._ausencia_inicio = None
        self._ultima_captura = 0.0
        self._requiere_retiro = False

    def evaluar(self, frame, esquinas, ahora=None):
        ahora = ahora if ahora is not None else time.time()
        if esquinas is None:
            self._ultimas = self._desde = None
            if self._ausencia_inicio is None:
                self._ausencia_inicio = ahora
            if self._requiere_retiro and ahora - self._ausencia_inicio >= self.segundos_retiro:
                self._requiere_retiro = False
            return False, "Esperando licencia..."
        self._ausencia_inicio = None
        if self._requiere_retiro or ahora - self._ultima_captura < self.segundos_entre:
            return False, "Licencia ya capturada - retírela"
        if self._ultimas is None or np.max(np.abs(esquinas - self._ultimas)) > self.tol:
            self._ultimas, self._desde = esquinas, ahora
            return False, "Licencia detectada - manténgala quieta"
        self._ultimas = esquinas
        n = nitidez(enderezar(frame, esquinas))
        if n < self.nitidez_min:
            return False, f"Imagen borrosa ({n:.0f}) - acerque o enfoque"
        if ahora - self._desde >= self.segundos_estable:
            self._ultima_captura, self._requiere_retiro, self._desde = ahora, True, None
            return True, "¡Capturada!"
        return False, "Quieta... capturando"
