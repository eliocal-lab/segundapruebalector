"""
ocr_licencia.py - OCR local (Tesseract) de la licencia de conducir de Guatemala (v1.4).

Diseño real de la licencia (frente), calibrado con una captura real:
    REPÚBLICA DE GUATEMALA / LICENCIA DE CONDUCIR / DEPARTAMENTO DE TRÁNSITO
    NÚMERO DE LICENCIA   2309240930101   (13 dígitos = CUI/DPI)
    NOMBRES              CRISTOPHER DAVID
    APELLIDOS            REYES / CHAVARRIA   (puede ocupar 2 líneas)
    NÚMERO DE DOCUMENTO  1-5058590
    VENCIMIENTO          08/10/2028
    Tipo: letra grande (A, B, C, M, E) a la derecha, SIN etiqueta "TIPO".
    El frente NO trae fecha de emisión ni de nacimiento (quedan opcionales).

Estrategia: varias lecturas en paralelo (bloque y "texto disperso"), lector por ETIQUETAS del diseño
guatemalteco (tolera etiquetas mal leídas: LICENGIA, APELLIDDS...), CUI validado con dígito verificador,
y plantilla de campos opcional (recuadros marcados sobre una foto real).
"""
import difflib
import os
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import cv2
import pytesseract

MESES = {"ENE": 1, "FEB": 2, "MAR": 3, "ABR": 4, "MAY": 5, "JUN": 6, "JUL": 7, "AGO": 8, "SEP": 9,
         "SET": 9, "OCT": 10, "NOV": 11, "DIC": 12, "JAN": 1, "APR": 4, "AUG": 8, "DEC": 12}

PALABRAS_NO_NOMBRE = {
    "REPUBLICA", "GUATEMALA", "LICENCIA", "LICENCIAS", "CONDUCIR", "POLICIA", "NACIONAL", "CIVIL", "DEPARTAMENTO",
    "TRANSITO", "TIPO", "CLASE", "FECHA", "FECHAS", "NACIMIENTO", "EMISION", "VENCIMIENTO", "VENCE", "CUI", "DPI",
    "NO", "NUMERO", "SEXO", "NACIONALIDAD", "GUATEMALTECA", "GUATEMALTECO", "DIRECCION", "FIRMA", "TITULAR",
    "RESTRICCIONES", "RESTRICCION", "SANGRE", "DOMICILIO", "DE", "LA", "EL", "DEL", "PNC", "EXPEDICION", "EXPIRA",
    "VALIDA", "HASTA", "EJEMPLO", "FICTICIA", "NOMBRE", "NOMBRES", "APELLIDO", "APELLIDOS", "LUGAR", "CATEGORIA",
    "MASCULINO", "FEMENINO", "VIGENCIA", "DOCUMENTO", "SALIDA", "ENTRADA", "INDEPENDENCIA", "ANOS", "MINISTERIO",
    "GOBERNACION", "GENERAL", "SERIE", "TUE", "MON", "WED", "THU", "FRI", "SAT", "SUN",
}
# Etiquetas del diseño guatemalteco -> campo
ETIQUETAS = {
    "NUMERO DE LICENCIA": "lic", "NO DE LICENCIA": "lic", "LICENCIA NO": "lic",
    "NOMBRES": "nom", "NOMBRE": "nom",
    "APELLIDOS": "ape", "APELLIDO": "ape",
    "NUMERO DE DOCUMENTO": "doc", "NO DE DOCUMENTO": "doc",
    "VENCIMIENTO": "ven", "FECHA DE VENCIMIENTO": "ven", "VENCE": "ven",
    "FECHA DE NACIMIENTO": "nac", "NACIMIENTO": "nac",
    "FECHA DE EMISION": "emi", "EMISION": "emi",
    "TIPO": "tip", "TIPO DE LICENCIA": "tip", "CATEGORIA": "tip",
}
REQUERIDOS = ("nombre", "cui", "tipo", "fecha_vencimiento")  # lo que trae el frente de la licencia
CAMPOS_PLANTILLA = [("nombre", "Nombres + apellidos"), ("cui", "Número de licencia (CUI)"),
                    ("numero_documento", "Número de documento"), ("tipo", "Tipo (letra grande)"),
                    ("fecha_vencimiento", "Vencimiento"), ("fecha_emision", "Fecha de emisión (si existe)"),
                    ("fecha_nacimiento", "Fecha de nacimiento (si existe)")]

_idioma_efectivo = None
TESSERACT_ACTUAL = None
_TESSDATA_ORIGINAL = os.environ.get("TESSDATA_PREFIX")


# ================================================================== configuración de Tesseract
def configurar_tesseract(ruta_config=None):
    global _idioma_efectivo, TESSERACT_ACTUAL
    from rutas import buscar_tesseract
    exe, tessdata = buscar_tesseract(ruta_config)
    if exe:
        pytesseract.pytesseract.tesseract_cmd = exe
        junto = os.path.join(os.path.dirname(exe), "tessdata")
        if tessdata:
            os.environ["TESSDATA_PREFIX"] = tessdata
        elif os.path.isdir(junto) and any(f.endswith(".traineddata") for f in os.listdir(junto)):
            os.environ["TESSDATA_PREFIX"] = junto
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
    global _idioma_efectivo
    if _idioma_efectivo is None:
        disponibles = idiomas_instalados()
        pedidos = [i for i in idioma.split("+") if i in disponibles]
        _idioma_efectivo = "+".join(pedidos) or ("eng" if "eng" in disponibles else idioma)
    return _idioma_efectivo


def _idioma_digitos():
    return "eng" if "eng" in idiomas_instalados() else idioma_valido()


# ================================================================== imagen -> texto
def variantes(img, ancho_min=1800):
    gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    if gris.shape[1] < ancho_min:
        f = ancho_min / gris.shape[1]
        gris = cv2.resize(gris, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
    gris = cv2.fastNlMeansDenoising(gris, h=8)
    gris = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gris)
    adapt = cv2.adaptiveThreshold(gris, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 41, 15)
    _, otsu = cv2.threshold(cv2.GaussianBlur(gris, (3, 3), 0), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return {"gris": gris, "adapt": adapt, "otsu": otsu}


def _datos_a_texto(datos):
    lineas, confs = {}, []
    for i, palabra in enumerate(datos["text"]):
        palabra, conf = palabra.strip(), float(datos["conf"][i])
        if not palabra or conf < 0:
            continue
        lineas.setdefault((datos["block_num"][i], datos["par_num"][i], datos["line_num"][i]), []).append(palabra)
        confs.append(conf)
    texto = "\n".join(" ".join(p) for _, p in sorted(lineas.items()))
    return texto, (sum(confs) / len(confs) if confs else 0.0)


def _ocr(imagen, idioma, config):
    return _datos_a_texto(pytesseract.image_to_data(imagen, lang=idioma, config=config,
                                                    output_type=pytesseract.Output.DICT))


def leer_lecturas(img, idioma="spa+eng"):
    """4 lecturas en paralelo: bloque (psm 6) y texto disperso (psm 11). El modo disperso es el que mejor
    funciona con la licencia guatemalteca (foto, hologramas y fondo de seguridad)."""
    idioma = idioma_valido(idioma)
    v = variantes(img)
    trabajos = [(v["gris"], "--oem 1 --psm 11"), (v["otsu"], "--oem 1 --psm 11"),
                (v["gris"], "--oem 1 --psm 6"), (v["adapt"], "--oem 1 --psm 6")]
    with ThreadPoolExecutor(max_workers=len(trabajos)) as ex:
        return list(ex.map(lambda t: _ocr(t[0], idioma, t[1]), trabajos))


def leer_digitos(img):
    v = variantes(img)
    cfg = "--oem 1 --psm {} -c tessedit_char_whitelist=0123456789-"
    with ThreadPoolExecutor(max_workers=2) as ex:
        return [t for t, _ in ex.map(lambda t: _ocr(t[0], _idioma_digitos(), t[1]),
                                     [(v["gris"], cfg.format(11)), (v["adapt"], cfg.format(11))])]


def leer_letra_tipo(img):
    """La letra grande del tipo (A/B/C/M/E) está en la parte inferior derecha de la licencia, sin etiqueta."""
    h, w = img.shape[:2]
    zona = img[int(h * 0.45):int(h * 0.95), int(w * 0.65):int(w * 0.97)]
    if zona.size == 0:
        return ""
    g = cv2.cvtColor(zona, cv2.COLOR_BGR2GRAY) if zona.ndim == 3 else zona
    f = max(1.0, 500.0 / max(g.shape[1], 1))
    g = cv2.resize(g, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
    _, otsu = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    trabajos = [(im, psm) for im in (g, 255 - g, otsu) for psm in (6, 11)]
    def una(t):
        return pytesseract.image_to_string(t[0], lang=_idioma_digitos(),
                                           config=f"--oem 1 --psm {t[1]} -c tessedit_char_whitelist=ABCME")
    with ThreadPoolExecutor(max_workers=len(trabajos)) as ex:
        votos = [x for t in ex.map(una, trabajos) for x in t.split() if len(x) == 1]
    return Counter(votos).most_common(1)[0][0] if votos else ""


# ================================================================== utilidades
def _sin_acentos(s):
    return s.translate(str.maketrans("ÁÉÍÓÚÜÑáéíóúüñ", "AEIOUUNaeiouun"))


_CONFUSIONES = {"O": "0", "o": "0", "D": "0", "Q": "0", "I": "1", "l": "1", "|": "1", "i": "1",
                "Z": "2", "S": "5", "B": "8", "G": "6", "b": "6"}


def _digitos_corregidos(s):
    return s.translate(str.maketrans(_CONFUSIONES))


def cui_valido(cui):
    """Dígito verificador del CUI/DPI guatemalteco (13 dígitos: 8 + verificador + depto(2) + municipio(2))."""
    if not re.fullmatch(r"\d{13}", cui or ""):
        return False
    if not (1 <= int(cui[9:11]) <= 22) or not (1 <= int(cui[11:13]) <= 40):
        return False
    return sum(int(d) * (i + 2) for i, d in enumerate(cui[:8])) % 11 == int(cui[8])


def formatear_cui(cui):
    cui = (cui or "").replace(" ", "")
    return f"{cui[:4]} {cui[4:9]} {cui[9:]}" if len(cui) == 13 else cui


def candidatos_cui(texto):
    res = []
    lineas = [l for l in texto.splitlines() if l.strip()]
    bloques = lineas + [a + " " + b for a, b in zip(lineas, lineas[1:])]
    for linea in bloques:
        tokens = []
        for t in re.findall(r"[0-9OoDQIl|SZBGb]+", linea):
            if sum(c.isdigit() for c in t) >= max(1, len(t) // 2):
                tokens.append(_digitos_corregidos(t))
        for i in range(len(tokens)):
            acumulado = ""
            for j in range(i, len(tokens)):
                acumulado += tokens[j]
                if len(acumulado) == 13:
                    res.append(acumulado)
                if len(acumulado) >= 13:
                    break
        for t in tokens:
            if len(t) > 13:
                res += [t[k:k + 13] for k in range(len(t) - 12)]
    return res


def elegir_cui(textos):
    cands = [c for t in textos for c in set(candidatos_cui(t))]  # un voto por lectura
    validos = Counter(c for c in cands if cui_valido(c))
    if validos:
        orden = validos.most_common()
        return orden[0][0], True
    plausibles = Counter(c for c in cands if 1 <= int(c[9:11]) <= 22)
    if plausibles:
        return plausibles.most_common(1)[0][0], False
    return (Counter(cands).most_common(1)[0][0], False) if cands else ("", False)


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
    for m in re.finditer(r"([0-9OoIlSZB]{1,2})\s?[/\-\.]\s?([0-9OoIlSZB]{1,2})\s?[/\-\.]\s?([0-9OoIlSZB]{4}|[0-9]{2})(?![0-9])", linea):
        f = _a_fecha(*(_digitos_corregidos(g) for g in m.groups()))
        if f:
            res.append((m.start(), f))
    for m in re.finditer(r"(\d{1,2})\s?[/\-\.\s]\s?([A-Z]{3})[A-Z]*\s?[/\-\.\s]\s?(\d{2,4})", linea):
        f = _a_fecha(*m.groups())
        if f:
            res.append((m.start(), f))
    return [f for _, f in sorted(res)]


def _es_fecha_osd(linea):
    """Fecha/hora que el NVR imprime sobre el video (p. ej. '12-29-2026 Tue 15:45:26'): se ignora."""
    return bool(re.search(r"\d{1,2}:\d{2}", linea) or re.search(r"\b(MON|TUE|WED|THU|FRI|SAT|SUN|LUN|MAR|MIE|JUE|VIE|SAB|DOM)\b",
                                                                  _sin_acentos(linea.upper())))


# ================================================================== lector por etiquetas (diseño de Guatemala)
def _norm(s):
    return re.sub(r"[^A-Z ]", "", _sin_acentos(s.upper())).strip()


def _etiqueta(linea):
    """Devuelve el campo si la línea ES una etiqueta del diseño (aunque esté mal leída), o None."""
    n = _norm(linea)
    if not n or len(n) < 4 or re.search(r"\d", linea.replace("0", "O")[:0]):
        return None
    mejor, campo = 0.0, None
    for et, c in ETIQUETAS.items():
        r = difflib.SequenceMatcher(None, n, et).ratio()
        if r > mejor:
            mejor, campo = r, c
    return campo if mejor >= 0.78 else None


def _parece_etiqueta(palabra):
    if palabra in PALABRAS_NO_NOMBRE:
        return True
    return len(palabra) >= 5 and any(difflib.SequenceMatcher(None, palabra, w).ratio() >= 0.78
                                     for w in PALABRAS_NO_NOMBRE if len(w) >= 5)


def _palabras_nombre(linea):
    """Palabras de nombre: solo letras, en MAYÚSCULAS, 2+ letras, que no sean del diseño."""
    res = []
    for p in re.findall(r"[A-Za-zÁÉÍÓÚÑÜáéíóúñü]+", linea):
        if len(p) < 2 or not p.isupper():
            continue
        n = _sin_acentos(p)
        if not _parece_etiqueta(n):
            res.append(p)
    return res


def _linea_nombre(linea):
    """Puntaje de una línea como nombre (0 = no es nombre)."""
    if re.search(r"\d", linea):
        return 0
    pal = _palabras_nombre(linea)
    largas = [p for p in pal if len(p) >= 3]
    letras = sum(c.isalpha() for c in linea)
    if not largas or letras == 0 or sum(len(p) for p in pal) / letras < 0.7:
        return 0
    return sum(len(p) for p in largas)


def leer_por_etiquetas(texto):
    """Lee los campos buscando las etiquetas impresas y tomando lo que viene después (misma línea o siguientes)."""
    lineas = [l.strip() for l in texto.splitlines() if l.strip() and not _es_fecha_osd(l)]
    res = {}
    i = 0
    while i < len(lineas):
        campo = _etiqueta(lineas[i])
        if not campo:
            i += 1
            continue
        siguientes = []
        for j in range(i + 1, min(i + 5, len(lineas))):
            if _etiqueta(lineas[j]):
                break
            siguientes.append(lineas[j])
        if campo == "lic":
            cui, ok = elegir_cui(siguientes[:2])
            if cui:
                res.setdefault("cui", (cui, ok))
        elif campo == "nom":
            puntuadas = [(s, _linea_nombre(s)) for s in siguientes[:3]]
            mejor = max(puntuadas, key=lambda t: t[1], default=("", 0))
            if mejor[1]:
                res.setdefault("nombres", " ".join(_palabras_nombre(mejor[0])))
        elif campo == "ape":
            partes = [" ".join(_palabras_nombre(s)) for s in siguientes[:4] if _linea_nombre(s)]
            if partes:
                res.setdefault("apellidos", " ".join(partes[:2]))
        elif campo == "doc":
            for s in siguientes[:2]:
                m = re.search(r"([0-9OoIlSB]{1,2})\s*[-–—]\s*([0-9OoIlSB]{5,9})", s)
                if m:
                    res.setdefault("doc", f"{_digitos_corregidos(m.group(1))}-{_digitos_corregidos(m.group(2))}")
                    break
        elif campo in ("ven", "nac", "emi"):
            for s in [lineas[i]] + siguientes[:2]:
                f = _fechas_en(s)
                if f:
                    res.setdefault(campo, f[0])
                    break
        elif campo == "tip":
            for s in [lineas[i]] + siguientes[:1]:
                m = re.search(r"\b([ABCME])\b", _sin_acentos(s.upper()).split("TIPO")[-1])
                if m:
                    res.setdefault("tipo", m.group(1))
                    break
        i += 1
    return res


_DOC = re.compile(r"(?<![0-9])([0-9])\s*[-–—]\s*([0-9OoIlSB]{6,8})(?![0-9])")


def leer_por_posicion(texto):
    """Orden del diseño: NÚMERO (13 dígitos) -> NOMBRES -> APELLIDOS (1-2 líneas) -> NÚMERO DE DOCUMENTO."""
    lineas = [l.strip() for l in texto.splitlines() if l.strip() and not _es_fecha_osd(l)]
    res = {}
    for l in lineas:
        m = _DOC.search(l)
        if m and not re.search(r"\d{9,}", l.replace(" ", "")):
            res["doc"] = f"{m.group(1)}-{_digitos_corregidos(m.group(2))}"
            break
    inicio = None
    for i, l in enumerate(lineas):
        if any(len(c) == 13 for c in [re.sub(r"\D", "", _digitos_corregidos(t)) for t in [l]]) or \
                (candidatos_cui(l) and re.search(r"\d{6,}", l.replace(" ", ""))):
            inicio = i
            break
    if inicio is None:
        return res
    nombres = []
    for l in lineas[inicio + 1:inicio + 12]:
        if _DOC.search(l) or _fechas_en(l) or _etiqueta(l) in ("doc", "ven", "nac", "emi"):
            break
        if _linea_nombre(l):
            nombres.append(" ".join(p for p in _palabras_nombre(l) if len(p) >= 2))
    if nombres:
        res["nombres"] = nombres[0]
        if len(nombres) > 1:
            res["apellidos"] = " ".join(nombres[1:3])
    return res


def _elegir_parte(cands):
    """Entre lecturas de la misma parte del nombre, prefiere la más completa respaldada por otras
    (p. ej. 'CRISTOPHER DAVID' sobre 'CRISTOPHER')."""
    cands = [c for c in cands if c]
    if not cands:
        return ""
    def puntaje(c):
        return (sum(1 for x in cands if c.startswith(x) or x.startswith(c)), len(c))
    return max(set(cands), key=puntaje)


def tipo_suelto(texto):
    """La letra del tipo aparece sola en una línea (A, B, C, M, E)."""
    letras = [l.strip().strip(".,:;'\"()[]|") for l in texto.splitlines()]
    letras = [l.upper() for l in letras if len(l) == 1 and l.upper() in "ABCME"]
    return Counter(letras).most_common(1)[0][0] if letras else ""


def _votar(valores):
    valores = [v for v in valores if v]
    return Counter(valores).most_common(1)[0][0] if valores else ""


def _fmt(d):
    return d.strftime("%d/%m/%Y") if d else ""


# ================================================================== análisis de textos
def _analizar_textos(textos, confianza, textos_digitos=()):
    textos = [t for t in textos if t]
    por_etiqueta = [leer_por_etiquetas(t) for t in textos]
    # CUI: primero el que viene después de "NÚMERO DE LICENCIA" y es válido; luego cualquier 13 dígitos válido
    cuis_etq = [r["cui"][0] for r in por_etiqueta if "cui" in r and r["cui"][1]]
    if cuis_etq:
        cui, cui_ok = Counter(cuis_etq).most_common(1)[0][0], True
    else:
        limpios = ["\n".join(l for l in t.splitlines() if not _es_fecha_osd(l)) for t in textos]
        cui, cui_ok = elegir_cui(limpios + list(textos_digitos))
    por_posicion = [leer_por_posicion(t) for t in textos]
    nombres = _elegir_parte([r.get("nombres", "") for r in por_etiqueta]) or \
        _elegir_parte([r.get("nombres", "") for r in por_posicion])
    apellidos = _elegir_parte([r.get("apellidos", "") for r in por_etiqueta]) or \
        _elegir_parte([r.get("apellidos", "") for r in por_posicion])
    nombre = " ".join(x for x in (nombres, apellidos) if x)
    fechas = {}
    for clave in ("ven", "nac", "emi"):
        fechas[clave] = _votar([_fmt(r.get(clave)) for r in por_etiqueta])
    if not fechas["ven"]:  # sin etiqueta: la fecha futura más lejana es el vencimiento
        todas = [f for t in textos for l in t.splitlines() if not _es_fecha_osd(l) for f in _fechas_en(l)]
        futuras = [f for f in todas if f.year >= date.today().year - 1 and f.year <= date.today().year + 15]
        if futuras:
            fechas["ven"] = _fmt(Counter(futuras).most_common(1)[0][0])
    tipo = _votar([r.get("tipo", "") for r in por_etiqueta]) or _votar([tipo_suelto(t) for t in textos])
    return {
        "nombre": nombre, "cui": formatear_cui(cui), "_cui_ok": cui_ok,
        "numero_licencia": formatear_cui(cui),
        "numero_documento": _votar([r.get("doc", "") for r in por_etiqueta]) or
                            _votar([r.get("doc", "") for r in por_posicion]),
        "tipo": tipo,
        "fecha_emision": fechas["emi"], "fecha_vencimiento": fechas["ven"], "fecha_nacimiento": fechas["nac"],
        "confianza_ocr": round(confianza, 1),
        "texto_ocr": "\n----\n".join(textos),
    }


# ================================================================== plantilla de campos
def recorte_plantilla(img, rel, margen=0.01):
    h, w = img.shape[:2]
    x0, y0, x1, y1 = rel
    x0, x1 = sorted((max(0, int((x0 - margen) * w)), min(w, int((x1 + margen) * w))))
    y0, y1 = sorted((max(0, int((y0 - margen) * h)), min(h, int((y1 + margen) * h))))
    return img[y0:y1, x0:x1]


def leer_campo(img, rel, campo, idioma="spa+eng"):
    rec = recorte_plantilla(img, rel)
    if rec.size == 0:
        return ""
    gris = cv2.cvtColor(rec, cv2.COLOR_BGR2GRAY) if rec.ndim == 3 else rec
    f = max(1.0, 1400.0 / max(gris.shape[1], 1)) if campo == "nombre" else max(1.0, 160.0 / max(gris.shape[0], 1))
    gris = cv2.resize(gris, None, fx=min(f, 6), fy=min(f, 6), interpolation=cv2.INTER_CUBIC)
    gris = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(gris)
    gris = cv2.copyMakeBorder(gris, 20, 20, 20, 20, cv2.BORDER_REPLICATE)
    idioma = idioma_valido(idioma)
    if campo in ("cui", "numero_licencia"):
        textos = [_ocr(gris, _idioma_digitos(), f"--oem 1 --psm {p} -c tessedit_char_whitelist=0123456789")[0]
                  for p in (7, 6)]
        textos.append(_ocr(gris, idioma, "--oem 1 --psm 6")[0])
        return elegir_cui(textos)[0]
    if campo == "numero_documento":
        t = _ocr(gris, _idioma_digitos(), "--oem 1 --psm 7 -c tessedit_char_whitelist=0123456789-")[0]
        m = re.search(r"(\d{1,2})\s*-\s*(\d{5,9})", t)
        return f"{m.group(1)}-{m.group(2)}" if m else ""
    if campo == "tipo":
        t = _ocr(gris, _idioma_digitos(), "--oem 1 --psm 10 -c tessedit_char_whitelist=ABCME")[0].strip()
        return t[:1] if t[:1] in "ABCME" else ""
    texto = _ocr(gris, idioma, "--oem 1 --psm 6")[0]
    if campo == "nombre":
        lineas = [_palabras_nombre(l) for l in texto.splitlines()]
        lineas = [l for l in lineas if l and any(len(p) >= 3 for p in l)]
        return " ".join(w for l in lineas for w in l)
    fechas = _fechas_en(texto.replace("\n", " "))
    return fechas[0].strftime("%d/%m/%Y") if fechas else ""


# ================================================================== análisis completo
def _puntaje(d):
    return sum(bool(d.get(k)) for k in REQUERIDOS) + 3 * bool(d.get("_cui_ok"))


def _cui_dudoso(textos):
    """El verificador no cubre los últimos 4 dígitos (depto/municipio): si hay 2+ válidos distintos, es dudoso."""
    validos = Counter(c for t in textos for c in set(candidatos_cui(t)) if cui_valido(c))
    orden = validos.most_common(2)
    return len(orden) == 2 and orden[0][1] - orden[1][1] < 2


def _leer_generico(img, idioma):
    lect = leer_lecturas(img, idioma)
    textos = [t for t, _ in lect]
    conf = sum(c for _, c in lect) / max(len(lect), 1)
    d = _analizar_textos(textos, conf)
    if not d["_cui_ok"] or _cui_dudoso(textos):
        digitos = leer_digitos(img)
        d2 = _analizar_textos(textos, conf, digitos)
        if d2["_cui_ok"]:
            d.update(cui=d2["cui"], numero_licencia=d2["numero_licencia"], _cui_ok=True)
        if _cui_dudoso(textos + digitos):
            d["_cui_dudoso"] = True
    if not d["tipo"]:
        d["tipo"] = leer_letra_tipo(img)
    return d


def analizar(img, idioma="spa+eng", plantilla=None):
    plantilla = {k: v for k, v in (plantilla or {}).items() if v}
    d = _leer_generico(img, idioma)
    if not d["cui"] and not d["nombre"] and not plantilla:  # ¿licencia al revés?
        d2 = _leer_generico(cv2.rotate(img, cv2.ROTATE_180), idioma)
        if _puntaje(d2) > _puntaje(d):
            d = d2
            d["_girada"] = True
    for campo, rel in plantilla.items():
        try:
            valor = leer_campo(img, rel, campo, idioma)
        except Exception:
            valor = ""
        if not valor:
            continue
        if campo in ("cui", "numero_licencia"):
            if cui_valido(valor) or not d.get("_cui_ok"):
                d["cui"] = d["numero_licencia"] = formatear_cui(valor)
                d["_cui_ok"] = cui_valido(valor)
        else:
            d[campo] = valor
    if plantilla:
        d["texto_ocr"] += "\n[plantilla aplicada]"
    return _cerrar(d)


def _cerrar(d):
    cui_ok = d.pop("_cui_ok", False) or cui_valido(d.get("cui", "").replace(" ", ""))
    girada = d.pop("_girada", False)
    dudoso = d.pop("_cui_dudoso", False)
    d.setdefault("numero_documento", "")
    faltan = [k for k in REQUERIDOS if not d.get(k)]
    obs = []
    if faltan:
        obs.append("Falta: " + ", ".join(faltan))
    if d["cui"] and not cui_ok:
        obs.append("CUI no pasa dígito verificador")
    try:
        if d["fecha_vencimiento"] and datetime.strptime(d["fecha_vencimiento"], "%d/%m/%Y").date() < date.today():
            obs.append("LICENCIA VENCIDA")
    except ValueError:
        pass
    if girada:
        obs.append("licencia leída al revés")
    if dudoso:
        obs.append("verifique los últimos 4 dígitos del CUI")
    d["estado"] = "OK" if (not faltan and cui_ok and not dudoso) else "REVISAR"
    d["observaciones"] = "; ".join(obs)
    return d


def analizar_texto(texto, confianza=0.0):
    return _cerrar(_analizar_textos([texto], confianza))
