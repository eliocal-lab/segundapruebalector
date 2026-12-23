"""
rutas.py - Ubicación de archivos en desarrollo y dentro del .exe (PyInstaller).
- Recursos empaquetados (Tesseract, ícono): sys._MEIPASS
- Datos (base de datos, fotos, configuración): carpeta "LectorLicencias_datos" junto al .exe
  (si no hay permiso de escritura, usa %APPDATA%\\LectorLicencias).
"""
import os
import shutil
import subprocess
import sys

CONGELADO = getattr(sys, "frozen", False)
_carpeta_datos = None


def carpeta_programa():
    return os.path.dirname(os.path.abspath(sys.executable if CONGELADO else __file__))


def recurso(*partes):
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), *partes)


def carpeta_datos():
    global _carpeta_datos
    if _carpeta_datos:
        return _carpeta_datos
    ruta = os.path.join(carpeta_programa(), "LectorLicencias_datos")
    try:
        os.makedirs(ruta, exist_ok=True)
        prueba = os.path.join(ruta, ".escritura")
        open(prueba, "w").close()
        os.remove(prueba)
    except OSError:
        ruta = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "LectorLicencias")
        os.makedirs(ruta, exist_ok=True)
    _carpeta_datos = ruta
    return ruta


def dato(*partes):
    return os.path.join(carpeta_datos(), *partes)


def _rutas_registro():
    """Ubicación de Tesseract según el registro de Windows (instalación por usuario o global)."""
    rutas = []
    if os.name != "nt":
        return rutas
    try:
        import winreg
        for raiz in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for sub in (r"Software\Tesseract-OCR", r"Software\WOW6432Node\Tesseract-OCR"):
                try:
                    with winreg.OpenKey(raiz, sub) as k:
                        rutas.append(os.path.join(winreg.QueryValueEx(k, "InstallDir")[0], "tesseract.exe"))
                except OSError:
                    pass
    except ImportError:
        pass
    return rutas


def tesseract_funciona(exe, tessdata=None):
    """Ejecuta 'tesseract --version' para confirmar que el programa realmente corre (DLLs completas)."""
    try:
        env = dict(os.environ)
        if tessdata:
            env["TESSDATA_PREFIX"] = tessdata
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        r = subprocess.run([exe, "--version"], stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
                           env=env, creationflags=flags)
        return r.returncode == 0
    except Exception:
        return False


def candidatos_tesseract(ruta_config=None):
    exe = "tesseract.exe" if os.name == "nt" else "tesseract"
    lista = [(recurso("tesseract", exe), recurso("tesseract", "tessdata"))]          # incluido en el .exe
    lista.append((os.path.join(carpeta_programa(), "tesseract", exe),
                  os.path.join(carpeta_programa(), "tesseract", "tessdata")))       # carpeta junto al .exe
    otros = [ruta_config,
             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR", "tesseract.exe"),
             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Tesseract-OCR", "tesseract.exe"),
             r"C:\Program Files\Tesseract-OCR\tesseract.exe",
             r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
             *_rutas_registro(), shutil.which("tesseract")]
    lista += [(o, None) for o in otros if o]
    return lista


def buscar_tesseract(ruta_config=None):
    """(ruta_tesseract, carpeta_tessdata) del primer Tesseract que exista y funcione; (None, None) si no hay."""
    vistos = set()
    for exe, tessdata in candidatos_tesseract(ruta_config):
        if not exe or exe in vistos or not os.path.isfile(exe):
            continue
        vistos.add(exe)
        if tessdata and not os.path.isdir(tessdata):
            tessdata = None
        if tesseract_funciona(exe, tessdata):
            return exe, tessdata
    return None, None
