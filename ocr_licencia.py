"""
ocr_licencia.py - OCR local (Tesseract) y extracción de campos de la licencia de conducir.
Campos: nombre, CUI, número de licencia, tipo, fecha de emisión, vencimiento y nacimiento.
Cada registro queda "OK" o "REVISAR" según qué tan completo y válido salió.
"""
import os
import re
from datetime import date

import cv2
import pytesseract

MESES = {"ENE": 1, "FEB": 2, "MAR": 3, "ABR": 4, "MAY": 5, "JUN": 6, "JUL": 7, "AGO": 8, "SEP": 9,
         "SET": 9, "OCT": 10, "NOV": 11, "DIC": 12, "JAN": 1, "APR": 4, "AUG": 8, "DEC": 12}

PALABRAS_NO_NOMBRE = {
    "REPUBLICA", "GUATEMALA", "LICENCIA", "CONDUCIR", "POLICIA", "NACIONAL", "CIVIL", "DEPARTAMENTO",
    "TRANSITO", "TIPO", "CLASE", "FECHA", "NACIMIENTO", "EMISION", "VENCIMIENTO", "VENCE", "CUI", "DPI",
    "NO", "NUMERO", "SEXO", "NACIONALIDAD", "GUATEMALTECA", "GUATEMALTECO", "DIRECCION", "FIRMA",
    "RESTRICCIONES", "SANGRE", "DOMICILIO", "DE", "LA", "DEL", "PNC", "EXPEDICION", "EXPIRA", "VALIDA", "HASTA",
    "EJEMPLO", "FICTICIA",
}

_idioma_efectivo = None
TESSERACT_ACTUAL = None
_TESSDATA_ORIGINAL = os.environ.get("TESSDATA_PREFIX")  # valor del sistema, por si lo usa un Tesseract instalado


def configurar_tesseract(ruta_config=None):
    """Configura Tesseract (el incluido en el .exe tiene prioridad). Devuelve la ruta usada o None."""
    global _idioma_efectivo, TESSERACT_ACTUAL
    from rutas import buscar_tesseract
    exe, tessdata = buscar_tesseract(ruta_config)
    if exe:
        pytesseract.pytesseract.tesseract_cmd = exe
        junto = os.path.join(os.path.dirname(exe), "tessdata")
        if tessdata:                                   # Tesseract incluido en el .exe
            os.environ["TESSDATA_PREFIX"] = tessdata
        elif os.path.isdir(junto) and any(f.endswith(".traineddata") for f in os.listdir(junto)):
            os.environ["TESSDATA_PREFIX"] = junto      # instalación normal de Windows
        elif _TESSDATA_ORIGINAL:
            os.environ["TESSDATA_PREFIX"] = _TESSDATA_ORIGINAL
        else:
            os.environ.pop("TESSDATA_PREFIX", None)
    _idioma_efectivo = None
    TESSERACT_ACTUAL = exe
    return exe


def idiomas_instalados():
    try:
        return set(pytesseract.get_languages(config="")) - {"osd"}
    except Exception:
        return set()


def idioma_valido(idioma="spa+eng"):
    """Usa solo los idiomas instalados (si falta 'spa' usa 'eng' en lugar de fallar)."""
    global _idioma_efectivo
    if _idioma_efectivo is None:
        disponibles = idiomas_instalados()
        pedidos = [i for i in idioma.split("+") if i in disponibles]
        _idioma_efectivo = "+".join(pedidos) or ("eng" if "eng" in disponibles else idioma)
    return _idioma_efectivo


# ---------------------------------------------------------------- imagen -> texto
def preparar(img):
    gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    if gris.shape[1] < 1800:
        f = 1800 / gris.shape[1]
        gris = cv2.resize(gris, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
    gris = cv2.fastNlMeansDenoising(gris, h=10)
    gris = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gris)
    binaria = cv2.adaptiveThreshold(gris, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 41, 15)
    return gris, binaria


def leer_texto(img, idioma="spa+eng"):
    """Tesseract sobre dos variantes de la imagen. Devuelve (texto, confianza_promedio)."""
    idioma = idioma_valido(idioma)
    textos, confs = [], []
    for variante in preparar(img):
        datos = pytesseract.image_to_data(variante, lang=idioma, config="--oem 1 --psm 6",
                                          output_type=pytesseract.Output.DICT)
        lineas = {}
        for i, palabra in enumerate(datos["text"]):
            palabra, conf = palabra.strip(), float(datos["conf"][i])
            if not palabra or conf < 0:
                continue
            lineas.setdefault((datos["block_num"][i], datos["par_num"][i], datos["line_num"][i]), []).append(palabra)
            confs.append(conf)
        textos.append("\n".join(" ".join(p) for _, p in sorted(lineas.items())))
    return "\n".join(textos), (round(sum(confs) / len(confs), 1) if confs else 0.0)


# ---------------------------------------------------------------- utilidades
def _sin_acentos(s):
    return s.translate(str.maketrans("ÁÉÍÓÚÜÑáéíóúüñ", "AEIOUUNaeiouun"))


def _digitos_corregidos(s):
    return s.translate(str.maketrans({"O": "0", "o": "0", "D": "0", "Q": "0", "I": "1", "l": "1", "|": "1",
                                      "Z": "2", "S": "5", "B": "8", "G": "6"}))


def cui_valido(cui):
    """Dígito verificador del CUI/DPI guatemalteco (13 dígitos)."""
    if not re.fullmatch(r"\d{13}", cui or ""):
        return False
    if not (1 <= int(cui[9:11]) <= 22) or int(cui[11:13]) < 1:
        return False
    return sum(int(d) * (i + 2) for i, d in enumerate(cui[:8])) % 11 == int(cui[8])


def formatear_cui(cui):
    cui = (cui or "").replace(" ", "")
    return f"{cui[:4]} {cui[4:9]} {cui[9:]}" if len(cui) == 13 else cui


# ---------------------------------------------------------------- campos
def extraer_cui(texto):
    candidatos = []
    patron = r"[0-9OoDQIlSBZG|]{4}[\s\-\.]?[0-9OoDQIlSBZG|]{5}[\s\-\.]?[0-9OoDQIlSBZG|]{4}"
    for m in re.finditer(patron, texto):
        bruto = re.sub(r"[\s\-\.]", "", m.group())
        if sum(c.isdigit() for c in bruto) < 10:
            continue
        cui = _digitos_corregidos(bruto)
        if cui.isdigit() and len(cui) == 13:
            candidatos.append(cui)
    for cui in candidatos:
        if cui_valido(cui):
            return cui, True
    return (candidatos[0], False) if candidatos else ("", False)


def extraer_tipo(texto):
    t = _sin_acentos(texto.upper())
    m = re.search(r"\b(?:TIPO|CLASE|CATEGORIA)\s*(?:DE\s*LICENCIA)?\s*[:\-\.]?\s*\"?([ABCME])\b", t)
    if m:
        return m.group(1)
    m = re.search(r"\bLICENCIA\s+(?:TIPO\s+)?([ABCME])\b", t)
    return m.group(1) if m else ""


def _a_fecha(d, m, a):
    try:
        d, a = int(d), int(a)
        m = int(m) if str(m).isdigit() else MESES.get(str(m).upper()[:3])
        if m is None:
            return None
        if a < 100:
            a += 2000 if a <= (date.today().year % 100) + 15 else 1900
        return date(a, m, d) if 1900 <= a <= 2100 else None
    except (ValueError, TypeError):
        return None


def _fechas_en(linea):
    linea = _sin_acentos(linea.upper())
    res = []
    for m in re.finditer(r"([0-9OoIlSZB]{1,2})\s?[/\-\.]\s?([0-9OoIlSZB]{1,2})\s?[/\-\.]\s?([0-9OoIlSZB]{2,4})", linea):
        f = _a_fecha(*(_digitos_corregidos(g) for g in m.groups()))
        if f:
            res.append((m.start(), f))
    for m in re.finditer(r"(\d{1,2})\s?[/\-\.\s]\s?([A-Z]{3})[A-Z]*\s?[/\-\.\s]\s?(\d{2,4})", linea):
        f = _a_fecha(*m.groups())
        if f:
            res.append((m.start(), f))
    return [f for _, f in sorted(res)]


ETIQUETAS_FECHA = {
    "nacimiento": ("NACIM", "NAC.", "F. NAC", "FECHA NAC", "NACI"),
    "emision": ("EMISION", "EMITIDA", "EXPEDICION", "EXPEDIDA", "EMIS", "F. EMI"),
    "vencimiento": ("VENCIMIENTO", "VENCE", "VENC", "EXPIRA", "VALIDA HASTA", "VIGENCIA"),
}


def extraer_fechas(texto):
    lineas = [_sin_acentos(l.upper()) for l in texto.splitlines() if l.strip()]
    res = {"nacimiento": None, "emision": None, "vencimiento": None}
    for i, linea in enumerate(lineas):
        for campo, etiquetas in ETIQUETAS_FECHA.items():
            if res[campo] is None and any(e in linea for e in etiquetas):
                fechas = _fechas_en(linea) or (_fechas_en(lineas[i + 1]) if i + 1 < len(lineas) else [])
                if fechas:
                    res[campo] = fechas[0]
    todas = sorted({f for l in lineas for f in _fechas_en(l)} - {v for v in res.values() if v})
    if res["nacimiento"] is None:
        viejas = [f for f in todas if f.year <= date.today().year - 16]
        if viejas:
            res["nacimiento"] = viejas[0]
            todas.remove(viejas[0])
    if res["vencimiento"] is None and todas:
        res["vencimiento"] = todas.pop()
    if res["emision"] is None and todas:
        res["emision"] = todas.pop()
    return res


def extraer_nombre(texto):
    lineas = [l.strip() for l in texto.splitlines() if l.strip()]
    norm = [_sin_acentos(l.upper()) for l in lineas]

    def limpio(l):
        return " ".join(p for p in re.findall(r"[A-ZÁÉÍÓÚÑÜ]{2,}", l.upper()) if _sin_acentos(p) not in PALABRAS_NO_NOMBRE)

    nombres = apellidos = ""
    for i, l in enumerate(norm):
        for etiqueta in ("APELLIDO", "NOMBRE"):
            if etiqueta in l:
                resto = limpio(lineas[i].upper().split(_sin_acentos(etiqueta), 1)[-1])
                valor = resto or (limpio(lineas[i + 1]) if i + 1 < len(lineas) else "")
                if etiqueta == "NOMBRE" and not nombres:
                    nombres = valor
                elif etiqueta == "APELLIDO" and not apellidos:
                    apellidos = valor
    if nombres or apellidos:
        return " ".join(x for x in (nombres, apellidos) if x).strip()
    candidatas = [limpio(l) for l in lineas if not re.search(r"\d", l)]
    candidatas = [c for c in candidatas if 2 <= len(c.split()) <= 6]
    return max(candidatas, key=len) if candidatas else ""


def extraer_numero_licencia(texto, cui):
    t = _sin_acentos(texto.upper())
    m = re.search(r"LICENCIA\s*(?:NO|NUM|NUMERO|#)\.?\s*[:\-]?\s*([0-9OoIlSB\- ]{5,20})", t)
    if m:
        num = _digitos_corregidos(re.sub(r"[\s\-]", "", m.group(1)))
        if num.isdigit():
            return num
    return cui  # en Guatemala la licencia suele llevar el número de CUI


def analizar(img, idioma="spa+eng"):
    texto, confianza = leer_texto(img, idioma)
    return analizar_texto(texto, confianza)


def analizar_texto(texto, confianza=0.0):
    cui, cui_ok = extraer_cui(texto)
    f = extraer_fechas(texto)
    fmt = lambda d: d.strftime("%d/%m/%Y") if d else ""
    datos = {
        "nombre": extraer_nombre(texto), "cui": formatear_cui(cui),
        "numero_licencia": formatear_cui(extraer_numero_licencia(texto, cui)), "tipo": extraer_tipo(texto),
        "fecha_emision": fmt(f["emision"]), "fecha_vencimiento": fmt(f["vencimiento"]),
        "fecha_nacimiento": fmt(f["nacimiento"]), "confianza_ocr": confianza, "texto_ocr": texto,
    }
    faltan = [k for k in ("nombre", "cui", "tipo", "fecha_vencimiento", "fecha_nacimiento") if not datos[k]]
    obs = []
    if faltan:
        obs.append("Falta: " + ", ".join(faltan))
    if cui and not cui_ok:
        obs.append("CUI no pasa dígito verificador")
    if f["vencimiento"] and f["vencimiento"] < date.today():
        obs.append("LICENCIA VENCIDA")
    datos["estado"] = "OK" if (not faltan and cui_ok) else "REVISAR"
    datos["observaciones"] = "; ".join(obs)
    return datos
